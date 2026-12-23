"""Receptionist routes: patient chat, appointments, slots, escalations and metrics.

Role mapping: ``reader`` = patient (own chat and appointments only), ``editor`` = receptionist,
``admin`` = practice manager. Objects of another workspace, or another patient's objects asked
for by a patient, are reported as 404.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import Admin, CurrentMember, DbSession, Editor, Member, not_found
from app.core.config import get_settings
from app.core.ratelimit import limiter
from app.db.models import (
    DEPARTMENTS,
    Appointment,
    AppointmentSlot,
    Escalation,
    PromptTestRun,
    PromptVersion,
    ReceptionEvalRun,
    ReceptionEvent,
    User,
)
from app.llm import build_client
from app.reception import appointments as appts
from app.reception import memory, orchestrator, prompts
from app.reception.handover import reference as esc_reference
from app.services import audit

router = APIRouter(prefix="/api/v1/reception", tags=["reception"])

STAFF = ("admin", "editor")


# --- chat -------------------------------------------------------------------------------------


class MessageIn(BaseModel):
    text: str = Field(min_length=1)
    session_id: int | None = None
    language: Literal["en", "hi", "te"] = "en"
    channel: Literal["text", "voice"] = "text"


class MessageOut(BaseModel):
    session_id: int
    language: str
    text: str
    kind: str
    intent: str
    confidence: float
    safety_level: str
    citations: list[dict[str, Any]]
    escalation: str | None
    appointment: str | None
    choices: list[str]


@router.post("/message", response_model=MessageOut)
def message(body: MessageIn, db: DbSession, member: CurrentMember) -> MessageOut:
    s = get_settings()
    text = body.text.strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The message is empty.")
    if len(text) > s.reception_max_message_chars:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The message is longer than {s.reception_max_message_chars} characters.",
        )
    if not limiter.check(f"reception:{member.user_id}", s.reception_per_minute, 60):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many messages, try again in a minute.",
            headers={"Retry-After": "60"},
        )
    session = memory.get_or_create(
        db,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        session_id=body.session_id,
        language=body.language,
    )
    reply = orchestrator.handle(
        db,
        session=session,
        workspace=member.workspace,
        user_id=member.user_id,
        role=member.role,
        levels=member.visible_levels,
        text=text,
        channel=body.channel,
    )
    db.commit()
    return MessageOut(**reply.__dict__)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, db: DbSession, member: CurrentMember) -> Response:
    if not memory.delete_own(
        db, workspace_id=member.workspace_id, user_id=member.user_id, session_id=session_id
    ):
        raise not_found("Session")
    audit.record(
        db,
        workspace_id=member.workspace_id,
        actor_id=member.user_id,
        action="reception_session.delete",
        entity_type="reception_session",
        entity_id=str(session_id),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- appointments -----------------------------------------------------------------------------


class AppointmentOut(BaseModel):
    id: int
    reference: str
    status: str
    department: str
    clinician: str
    starts_at: datetime
    patient: str | None
    decision_note: str | None
    created_at: datetime


def _appt_out(a: Appointment, s: AppointmentSlot, patient: str | None) -> AppointmentOut:
    return AppointmentOut(
        id=a.id,
        reference=a.reference,
        status=a.status,
        department=s.department,
        clinician=s.clinician,
        starts_at=s.starts_at,
        patient=patient,
        decision_note=a.decision_note,
        created_at=a.created_at,
    )


@router.get("/appointments", response_model=list[AppointmentOut])
def list_appointments(
    db: DbSession,
    member: CurrentMember,
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AppointmentOut]:
    stmt = (
        select(Appointment, AppointmentSlot, User.full_name)
        .join(AppointmentSlot, AppointmentSlot.id == Appointment.slot_id)
        .join(User, User.id == Appointment.patient_id)
        .where(Appointment.workspace_id == member.workspace_id)
    )
    staff = member.role in STAFF
    if not staff:
        stmt = stmt.where(Appointment.patient_id == member.user_id)
    if status_filter:
        stmt = stmt.where(Appointment.status == status_filter)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            Appointment.reference.ilike(like) | (User.full_name.ilike(like) if staff else False)
        )
    rows = db.execute(stmt.order_by(AppointmentSlot.starts_at.desc()).limit(limit)).all()
    return [_appt_out(a, s, name if staff else None) for a, s, name in rows]


def _load_appt(db: DbSession, member: Member, appointment_id: int) -> Appointment:
    appt = orchestrator.find_appointment(db, member.workspace_id, appointment_id)
    if appt is None or (member.role not in STAFF and appt.patient_id != member.user_id):
        raise not_found("Appointment")
    return appt


class DecisionIn(BaseModel):
    decision: Literal["confirmed", "rejected"]
    note: str | None = Field(default=None, max_length=300)


@router.post("/appointments/{appointment_id}/decision", response_model=AppointmentOut)
def decide(appointment_id: int, body: DecisionIn, db: DbSession, member: Editor) -> AppointmentOut:
    appt = _load_appt(db, member, appointment_id)
    try:
        appts.decide(db, appt, actor_id=member.user_id, decision=body.decision, note=body.note)
    except appts.NotAllowed as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"An appointment that is {appt.status} cannot be decided."
        ) from exc
    db.commit()
    slot = db.get(AppointmentSlot, appt.slot_id)
    assert slot is not None
    patient = db.get(User, appt.patient_id)
    return _appt_out(appt, slot, patient.full_name if patient else None)


@router.post("/appointments/{appointment_id}/cancel", response_model=AppointmentOut)
def cancel(appointment_id: int, db: DbSession, member: CurrentMember) -> AppointmentOut:
    appt = _load_appt(db, member, appointment_id)
    try:
        appts.cancel(db, appt, actor_id=member.user_id)
    except appts.NotAllowed as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"An appointment that is {appt.status} cannot be cancelled."
        ) from exc
    db.commit()
    slot = db.get(AppointmentSlot, appt.slot_id)
    assert slot is not None
    return _appt_out(appt, slot, None)


# --- slots ------------------------------------------------------------------------------------


class SlotOut(BaseModel):
    id: int
    department: str
    clinician: str
    starts_at: datetime
    duration_min: int
    is_open: bool
    booked_reference: str | None


class SlotIn(BaseModel):
    department: Literal["gp", "nurse", "blood_test", "pharmacist"]
    clinician: str = Field(min_length=2, max_length=80)
    starts_at: datetime
    duration_min: int = Field(default=10, ge=5, le=120)


class SlotPatch(BaseModel):
    is_open: bool


@router.get("/slots", response_model=list[SlotOut])
def list_slots(
    db: DbSession,
    member: Editor,
    day: date | None = None,
    department: str | None = None,
) -> list[SlotOut]:
    stmt = select(AppointmentSlot).where(AppointmentSlot.workspace_id == member.workspace_id)
    if department:
        if department not in DEPARTMENTS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown department.")
        stmt = stmt.where(AppointmentSlot.department == department)
    if day:
        start, end = appts.local_day_bounds(day)
        stmt = stmt.where(AppointmentSlot.starts_at >= start, AppointmentSlot.starts_at < end)
    else:
        stmt = stmt.where(AppointmentSlot.starts_at >= datetime.now(UTC))
    slots = db.scalars(stmt.order_by(AppointmentSlot.starts_at).limit(500)).all()
    active = dict(
        db.execute(
            select(Appointment.slot_id, Appointment.reference).where(
                Appointment.slot_id.in_([s.id for s in slots]),
                Appointment.status.in_(("requested", "confirmed")),
            )
        ).all()
    )
    return [
        SlotOut(
            id=s.id,
            department=s.department,
            clinician=s.clinician,
            starts_at=s.starts_at,
            duration_min=s.duration_min,
            is_open=s.is_open,
            booked_reference=active.get(s.id),
        )
        for s in slots
    ]


@router.post("/slots", response_model=SlotOut, status_code=status.HTTP_201_CREATED)
def create_slot(body: SlotIn, db: DbSession, member: Editor) -> SlotOut:
    if body.starts_at.tzinfo is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "starts_at must include a time zone."
        )
    exists = db.scalar(
        select(AppointmentSlot.id).where(
            AppointmentSlot.workspace_id == member.workspace_id,
            AppointmentSlot.clinician == body.clinician,
            AppointmentSlot.starts_at == body.starts_at,
        )
    )
    if exists is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That clinician already has this slot.")
    slot = AppointmentSlot(workspace_id=member.workspace_id, **body.model_dump(), is_open=True)
    db.add(slot)
    db.flush()
    audit.record(
        db,
        workspace_id=member.workspace_id,
        actor_id=member.user_id,
        action="slot.create",
        entity_type="appointment_slot",
        entity_id=str(slot.id),
    )
    db.commit()
    return SlotOut(
        **{k: getattr(slot, k) for k in SlotOut.model_fields if k != "booked_reference"},
        booked_reference=None,
    )


@router.patch("/slots/{slot_id}", response_model=SlotOut)
def patch_slot(slot_id: int, body: SlotPatch, db: DbSession, member: Editor) -> SlotOut:
    slot = db.scalar(
        select(AppointmentSlot).where(
            AppointmentSlot.id == slot_id, AppointmentSlot.workspace_id == member.workspace_id
        )
    )
    if slot is None:
        raise not_found("Slot")
    slot.is_open = body.is_open
    audit.record(
        db,
        workspace_id=member.workspace_id,
        actor_id=member.user_id,
        action="slot.open" if body.is_open else "slot.close",
        entity_type="appointment_slot",
        entity_id=str(slot.id),
    )
    db.commit()
    booked = db.scalar(
        select(Appointment.reference).where(
            Appointment.slot_id == slot.id, Appointment.status.in_(("requested", "confirmed"))
        )
    )
    return SlotOut(
        **{k: getattr(slot, k) for k in SlotOut.model_fields if k != "booked_reference"},
        booked_reference=booked,
    )


# --- escalations ------------------------------------------------------------------------------


class EscalationOut(BaseModel):
    id: int
    reference: str
    reason: str
    priority: str
    status: str
    summary: str
    patient: str | None
    assigned_to: int | None
    resolution_note: str | None
    created_at: datetime
    resolved_at: datetime | None


class EscalationPatch(BaseModel):
    status: Literal["open", "in_progress", "resolved"]
    resolution_note: str | None = Field(default=None, max_length=2000)


_PRIORITY_ORDER = {"emergency": 0, "high": 1, "normal": 2}


def _esc_out(e: Escalation, patient: str | None) -> EscalationOut:
    return EscalationOut(
        id=e.id,
        reference=esc_reference(e),
        reason=e.reason,
        priority=e.priority,
        status=e.status,
        summary=e.summary,
        patient=patient,
        assigned_to=e.assigned_to,
        resolution_note=e.resolution_note,
        created_at=e.created_at,
        resolved_at=e.resolved_at,
    )


@router.get("/escalations", response_model=list[EscalationOut])
def list_escalations(
    db: DbSession,
    member: Editor,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[EscalationOut]:
    stmt = (
        select(Escalation, User.full_name)
        .join(User, User.id == Escalation.patient_id)
        .where(Escalation.workspace_id == member.workspace_id)
    )
    if status_filter:
        stmt = stmt.where(Escalation.status == status_filter)
    rows = db.execute(stmt.order_by(Escalation.created_at.desc()).limit(500)).all()
    rows = sorted(rows, key=lambda r: (_PRIORITY_ORDER[r[0].priority], -r[0].id))
    return [_esc_out(e, n) for e, n in rows]


@router.patch("/escalations/{escalation_id}", response_model=EscalationOut)
def patch_escalation(
    escalation_id: int, body: EscalationPatch, db: DbSession, member: Editor
) -> EscalationOut:
    esc = db.scalar(
        select(Escalation).where(
            Escalation.id == escalation_id, Escalation.workspace_id == member.workspace_id
        )
    )
    if esc is None:
        raise not_found("Escalation")
    if body.status == "resolved" and not (body.resolution_note or "").strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A resolution note is required to resolve."
        )
    esc.status = body.status
    esc.assigned_to = member.user_id
    if body.resolution_note is not None:
        esc.resolution_note = body.resolution_note.strip()
    esc.resolved_at = datetime.now(UTC) if body.status == "resolved" else None
    audit.record(
        db,
        workspace_id=member.workspace_id,
        actor_id=member.user_id,
        action=f"escalation.{body.status}",
        entity_type="escalation",
        entity_id=str(esc.id),
    )
    db.commit()
    patient = db.get(User, esc.patient_id)
    return _esc_out(esc, patient.full_name if patient else None)


# --- metrics ----------------------------------------------------------------------------------


@router.get("/metrics")
def metrics(
    db: DbSession, member: Editor, days: int = Query(default=30, ge=1, le=365)
) -> dict[str, Any]:
    """Counts from stored events only. With no events, rates are null, not a made-up number."""
    since = datetime.now(UTC) - timedelta(days=days)
    ws = member.workspace_id
    ev = (
        select(ReceptionEvent)
        .where(ReceptionEvent.workspace_id == ws, ReceptionEvent.created_at >= since)
        .subquery()
    )
    total = db.scalar(select(func.count()).select_from(ev)) or 0
    by_outcome: dict[str, int] = dict(
        db.execute(select(ev.c.outcome, func.count()).group_by(ev.c.outcome)).all()
    )
    by_intent: dict[str, int] = dict(
        db.execute(select(ev.c.intent, func.count()).group_by(ev.c.intent)).all()
    )
    by_safety: dict[str, int] = dict(
        db.execute(select(ev.c.safety_level, func.count()).group_by(ev.c.safety_level)).all()
    )
    by_channel: dict[str, int] = dict(
        db.execute(select(ev.c.channel, func.count()).group_by(ev.c.channel)).all()
    )
    avg_latency = db.scalar(select(func.avg(ev.c.latency_ms)))
    p95_latency = db.scalar(select(func.percentile_cont(0.95).within_group(ev.c.latency_ms)))
    sessions = db.scalar(select(func.count(func.distinct(ev.c.session_id)))) or 0
    handovers = by_outcome.get("handover", 0) + by_outcome.get("safety", 0)
    esc_open = dict(
        db.execute(
            select(Escalation.priority, func.count())
            .where(Escalation.workspace_id == ws, Escalation.status != "resolved")
            .group_by(Escalation.priority)
        ).all()
    )
    appt_status = dict(
        db.execute(
            select(Appointment.status, func.count())
            .where(Appointment.workspace_id == ws, Appointment.created_at >= since)
            .group_by(Appointment.status)
        ).all()
    )

    def rate(n: int) -> float | None:
        return round(n / total, 3) if total else None

    return {
        "days": days,
        "messages": total,
        "conversations": sessions,
        "by_outcome": by_outcome,
        "by_intent": by_intent,
        "by_safety_level": by_safety,
        "by_channel": by_channel,
        "handover_rate": rate(handovers),
        "clarification_rate": rate(by_outcome.get("clarify", 0)),
        "answered_from_documents_rate": rate(by_outcome.get("info", 0)),
        "avg_latency_ms": round(float(avg_latency), 1) if avg_latency is not None else None,
        "p95_latency_ms": round(float(p95_latency), 1) if p95_latency is not None else None,
        "open_escalations_by_priority": esc_open,
        "appointments_by_status": appt_status,
    }


# --- prompts (practice manager) ---------------------------------------------------------------


class PromptTestOut(BaseModel):
    id: int
    passed: bool
    score: float | None
    model: str
    results: dict[str, Any]
    created_at: datetime


class PromptVersionOut(BaseModel):
    id: int
    name: str
    version: int
    status: str
    description: str
    body: str
    variables: list[str]
    change_note: str
    created_by: int | None
    created_at: datetime
    activated_at: datetime | None
    tests: list[PromptTestOut]


class PromptIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1, max_length=prompts.MAX_PROMPT_CHARS)
    change_note: str = Field(min_length=3, max_length=500)


def _prompt_out(db: DbSession, v: PromptVersion) -> PromptVersionOut:
    runs = db.scalars(
        select(PromptTestRun)
        .where(PromptTestRun.prompt_version_id == v.id)
        .order_by(PromptTestRun.id.desc())
    ).all()
    return PromptVersionOut(
        id=v.id,
        name=v.name,
        version=v.version,
        status=v.status,
        description=v.description,
        body=v.body,
        variables=list(v.variables),
        change_note=v.change_note,
        created_by=v.created_by,
        created_at=v.created_at,
        activated_at=v.activated_at,
        tests=[
            PromptTestOut(
                id=r.id,
                passed=r.passed,
                score=r.score,
                model=r.model,
                results=r.results,
                created_at=r.created_at,
            )
            for r in runs
        ],
    )


def _load_prompt(db: DbSession, member: Member, version_id: int) -> PromptVersion:
    v = db.scalar(
        select(PromptVersion).where(
            PromptVersion.id == version_id, PromptVersion.workspace_id == member.workspace_id
        )
    )
    if v is None:
        raise not_found("Prompt version")
    return v


@router.get("/prompts", response_model=list[PromptVersionOut])
def list_prompts(db: DbSession, member: Admin) -> list[PromptVersionOut]:
    prompts.sync_defaults(db, member.workspace_id)
    db.commit()
    rows = db.scalars(
        select(PromptVersion)
        .where(PromptVersion.workspace_id == member.workspace_id)
        .order_by(PromptVersion.name, PromptVersion.version.desc())
    ).all()
    return [_prompt_out(db, v) for v in rows]


@router.post("/prompts", response_model=PromptVersionOut, status_code=status.HTTP_201_CREATED)
def create_prompt(body: PromptIn, db: DbSession, member: Admin) -> PromptVersionOut:
    prompts.sync_defaults(db, member.workspace_id)
    try:
        v = prompts.create_version(
            db,
            workspace_id=member.workspace_id,
            name=body.name,
            body=body.body,
            change_note=body.change_note,
            actor_id=member.user_id,
        )
    except KeyError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown prompt name.") from None
    db.commit()
    return _prompt_out(db, v)


@router.post("/prompts/{version_id}/test", response_model=PromptVersionOut)
def test_prompt(version_id: int, db: DbSession, member: Admin) -> PromptVersionOut:
    v = _load_prompt(db, member, version_id)
    prompts.run_tests(
        db, v, build_client(), actor_id=member.user_id, practice=member.workspace.name
    )
    db.commit()
    return _prompt_out(db, v)


@router.post("/prompts/{version_id}/activate", response_model=PromptVersionOut)
def activate_prompt(version_id: int, db: DbSession, member: Admin) -> PromptVersionOut:
    v = _load_prompt(db, member, version_id)
    try:
        prompts.activate(db, v, actor_id=member.user_id)
    except prompts.ActivationRefused as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    db.commit()
    return _prompt_out(db, v)


@router.get("/llm")
def llm_status(member: Admin) -> dict[str, Any]:
    """Which providers are configured (never the credentials)."""
    s = get_settings()
    client = build_client()
    return {
        "providers": client.description,
        "answer_provider": s.answer_provider,
        "intent_llm_fallback": s.intent_llm_fallback,
        "timeout_seconds": s.llm_timeout_seconds,
        "retries": s.llm_retries,
    }


# --- receptionist evaluation ------------------------------------------------------------------


class EvalRunOut(BaseModel):
    id: int
    dataset: str
    metrics: dict[str, Any]
    created_at: datetime


@router.post("/evaluation/run", response_model=EvalRunOut, status_code=status.HTTP_201_CREATED)
def run_reception_eval(db: DbSession, member: Admin) -> EvalRunOut:
    from app.reception import evaluate

    metrics = evaluate.run(evaluate.load())
    row = ReceptionEvalRun(
        workspace_id=member.workspace_id,
        dataset=metrics["dataset"],
        metrics=metrics,
        created_by=member.user_id,
    )
    db.add(row)
    db.commit()
    return EvalRunOut(
        id=row.id, dataset=row.dataset, metrics=row.metrics, created_at=row.created_at
    )


@router.get("/evaluation/runs", response_model=list[EvalRunOut])
def list_reception_evals(db: DbSession, member: Admin) -> list[EvalRunOut]:
    rows = db.scalars(
        select(ReceptionEvalRun)
        .where(ReceptionEvalRun.workspace_id == member.workspace_id)
        .order_by(ReceptionEvalRun.id.desc())
        .limit(50)
    ).all()
    return [
        EvalRunOut(id=r.id, dataset=r.dataset, metrics=r.metrics, created_at=r.created_at)
        for r in rows
    ]
