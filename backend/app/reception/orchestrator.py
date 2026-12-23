"""Handle one patient message: safety first, then intent, then the matching flow.

The orchestrator never lets a model decide a safety reply, invent an appointment time, or
claim a booking that the database did not store. Information questions go to the existing
RAG pipeline (``services.chat.ask``), which cites the approved documents or abstains.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    Appointment,
    AppointmentSlot,
    Message,
    ReceptionEvent,
    ReceptionSession,
    UsageRecord,
)
from app.llm import LLMError, build_client
from app.reception import appointments as appts
from app.reception import handover, intents, memory, prompts, safety
from app.reception.texts import DEPARTMENT_NAMES, PRIORITY_NAMES, STATUS_NAMES, name, t
from app.services.chat import AskOptions, ask

APPOINTMENT_FLOWS = {
    "book_appointment": "book",
    "cancel_appointment": "cancel",
    "reschedule_appointment": "reschedule",
}

_YES = re.compile(
    r"^\s*(?:yes|y|yeah|yep|yup|ok|okay|sure|please do|confirm|go ahead|correct|हाँ|हां|haan|ha|"
    r"జీ|అవును|avunu|sare|సరే)\b",
    re.IGNORECASE,
)
_NO = re.compile(
    r"^\s*(?:no|n|nope|don'?t|do not|stop|not now|नहीं|nahi|nahin|వద్దు|vaddu|ledu|kaadu)\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"^\s*(?:option\s*|number\s*|no\.?\s*)?(\d{1,2})\s*[.)]?\s*$", re.IGNORECASE)


@dataclass
class Reply:
    session_id: int
    language: str
    text: str
    kind: str  # safety | declined | clarify | handover | info | appointment | greeting
    intent: str
    confidence: float
    safety_level: str = "ok"
    citations: list[dict[str, Any]] = field(default_factory=list)
    escalation: str | None = None
    appointment: str | None = None
    choices: list[str] = field(default_factory=list)


@dataclass
class Context:
    db: Session
    session: ReceptionSession
    workspace: Any
    user_id: int
    role: str
    levels: tuple[str, ...]
    language: str
    today: date
    state: dict[str, Any]


def _add_message(db: Session, session: ReceptionSession, role: str, content: str) -> None:
    if session.conversation_id is not None:
        db.add(Message(conversation_id=session.conversation_id, role=role, content=content))


def handle(
    db: Session,
    *,
    session: ReceptionSession,
    workspace: Any,
    user_id: int,
    role: str,
    levels: tuple[str, ...],
    text: str,
    channel: str = "text",
    today: date | None = None,
) -> Reply:
    started = time.perf_counter()
    ctx = Context(
        db=db,
        session=session,
        workspace=workspace,
        user_id=user_id,
        role=role,
        levels=levels,
        language=session.language,
        today=today or date.today(),
        state=memory.state(session),
    )
    reply = _route(ctx, text)
    memory.save(session, ctx.state)
    _add_message(db, session, "assistant", reply.text)
    db.add(
        ReceptionEvent(
            workspace_id=session.workspace_id,
            session_id=session.id,
            channel=channel,
            language=ctx.language,
            intent=reply.intent,
            confidence=reply.confidence,
            safety_level=reply.safety_level,
            outcome=reply.kind,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
    )
    db.flush()
    return reply


def _reply(ctx: Context, text: str, kind: str, intent: str, conf: float, **kw: Any) -> Reply:
    return Reply(
        session_id=ctx.session.id,
        language=ctx.language,
        text=text,
        kind=kind,
        intent=intent,
        confidence=conf,
        **kw,
    )


def _route(ctx: Context, text: str) -> Reply:
    lang = ctx.language

    # 1. A false alarm after an emergency reply.
    if ctx.state.get("safety_hold") and safety.is_not_now(text):
        _add_message(ctx.db, ctx.session, "user", text)
        ctx.state.pop("safety_hold", None)
        for esc_reason in ("safety_emergency",):
            handover.escalate(
                ctx.db,
                session=ctx.session,
                reason=esc_reason,
                extra={"Patient follow-up": "said it is not happening now"},
            )
        return _reply(ctx, t("not_now_ack", lang), "safety", "not_now", 1.0)

    # 2. Safety rules: before anything else, no model involved.
    check = safety.check(text)
    if check.level == "ok":
        check = _llm_safety(ctx, text, check)
    if check.level != "ok":
        _add_message(ctx.db, ctx.session, "user", text)
        return _safety_reply(ctx, check.level)

    # 3. Intent.
    result = intents.classify(text, today=ctx.today)
    flow = ctx.state.get("flow")
    switching = (
        result.confident
        and result.intent not in ("greeting", "unknown")
        and APPOINTMENT_FLOWS.get(result.intent) != flow
        and not (flow and result.intent == "book_appointment")
    )
    if flow and not switching:
        _add_message(ctx.db, ctx.session, "user", text)
        return _continue_flow(ctx, text, result)

    if not result.confident and not flow:
        result = _llm_intent(ctx, text, result)
    if not result.confident:
        _add_message(ctx.db, ctx.session, "user", text)
        tries = int(ctx.state.get("clarify", 0)) + 1
        ctx.state["clarify"] = tries
        if tries >= 2:
            ctx.state["clarify"] = 0
            return _handover(ctx, "low_confidence", result)
        return _reply(ctx, t("clarify", lang), "clarify", result.intent, result.confidence)

    ctx.state["clarify"] = 0
    memory.clear_flow(ctx.state)
    intent = result.intent

    if intent in intents.INFORMATION_INTENTS:
        return _information(ctx, text, result)

    _add_message(ctx.db, ctx.session, "user", text)
    if intent == "greeting":
        practice = getattr(ctx.workspace, "name", "the practice")
        return _reply(
            ctx, t("welcome", lang, practice=practice), "greeting", intent, result.confidence
        )
    if intent == "human":
        return _handover(ctx, "patient_request", result)
    if intent == "appointment_status":
        return _status(ctx, result)
    if intent in APPOINTMENT_FLOWS:
        if ctx.role != "reader":
            return _reply(
                ctx, t("staff_only_booking", lang), "appointment", intent, result.confidence
            )
        ctx.state["flow"] = APPOINTMENT_FLOWS[intent]
        ctx.state["slots"] = {}
        return _continue_flow(ctx, text, result)
    return _reply(ctx, t("clarify", lang), "clarify", intent, result.confidence)


# --- safety and handover ----------------------------------------------------------------------


def _safety_reply(ctx: Context, level: str) -> Reply:
    lang = ctx.language
    if level == "clinical_advice":
        return _reply(
            ctx, safety.reply(level, lang), "declined", "clinical_advice", 1.0, safety_level=level
        )
    reason = {"emergency": "safety_emergency", "self_harm": "safety_self_harm"}.get(
        level, "safety_urgent"
    )
    memory.clear_flow(ctx.state)
    esc = handover.escalate(ctx.db, session=ctx.session, reason=reason)
    parts = [
        safety.reply(level, lang),
        t("safety_flagged", lang, priority=name(PRIORITY_NAMES, esc.priority, lang)),
    ]
    if level == "emergency":
        ctx.state["safety_hold"] = True
        parts.append(safety.NOT_NOW.get(lang, safety.NOT_NOW["en"]))
    return _reply(
        ctx,
        " ".join(parts),
        "safety",
        level,
        1.0,
        safety_level=level,
        escalation=handover.reference(esc),
    )


def _handover(ctx: Context, reason: str, result: intents.IntentResult, prefix: str = "") -> Reply:
    esc = handover.escalate(ctx.db, session=ctx.session, reason=reason)
    ref = handover.reference(esc)
    memory.clear_flow(ctx.state)
    return _reply(
        ctx,
        prefix + t("handover", ctx.language, ref=ref),
        "handover",
        result.intent,
        result.confidence,
        escalation=ref,
    )


# --- information (RAG) ------------------------------------------------------------------------


def _information(ctx: Context, text: str, result: intents.IntentResult) -> Reply:
    answerer = None
    if get_settings().answer_provider == "llm":
        from app.answering.llm_answerer import LLMAnswerer

        # The practice's active prompts; claims are written in the patient's language.
        answerer = LLMAnswerer(
            system=prompts.system_prompt(
                ctx.db,
                ctx.workspace.id,
                "information_answer",
                practice=ctx.workspace.name,
                language=ctx.language,
            )
        )
    out = ask(
        ctx.db,
        workspace=ctx.workspace,
        user_id=ctx.user_id,
        levels=ctx.levels,
        conversation=_conversation(ctx),
        question=text,
        options=AskOptions(),
        answerer=answerer,
    )
    if out.status == "answered" and out.answer.strip() and not _uncovered(text, out.passages):
        note = "" if answerer is not None else t("info_language_note", ctx.language)
        body = note + out.answer
        return _reply(ctx, body, "info", result.intent, result.confidence, citations=out.citations)
    return _handover(ctx, "no_evidence", result, prefix=t("no_evidence", ctx.language))


def _conversation(ctx: Context) -> Any:
    from app.db.models import Conversation

    if ctx.session.conversation_id is None:
        return None
    return ctx.db.get(Conversation, ctx.session.conversation_id)


# --- appointments -----------------------------------------------------------------------------


def _status(ctx: Context, result: intents.IntentResult) -> Reply:
    lang = ctx.language
    items = appts.active_for_patient(ctx.db, workspace_id=ctx.workspace.id, patient_id=ctx.user_id)
    if not items:
        return _reply(
            ctx, t("no_appointments", lang), "appointment", result.intent, result.confidence
        )
    lines = [
        f"- {b.appointment.reference}: {appts.describe(b.slot, lang)}, "
        f"{name(STATUS_NAMES, b.appointment.status, lang)}"
        for b in items
    ]
    return _reply(
        ctx,
        t("list_appointments", lang, items="\n".join(lines)),
        "appointment",
        result.intent,
        result.confidence,
    )


def _continue_flow(ctx: Context, text: str, result: intents.IntentResult) -> Reply:
    flow = ctx.state.get("flow")
    slots: dict[str, str] = dict(ctx.state.get("slots") or {})
    for key, value in result.entities.as_dict().items():
        if key != "reference":
            slots[key] = value
    ctx.state["slots"] = slots
    if flow == "book":
        return _book(ctx, text, result)
    if flow in ("cancel", "reschedule"):
        return _change(ctx, text, result)
    memory.clear_flow(ctx.state)
    return _reply(ctx, t("clarify", ctx.language), "clarify", result.intent, result.confidence)


def _book(ctx: Context, text: str, result: intents.IntentResult) -> Reply:
    lang = ctx.language
    st = ctx.state
    slots = st["slots"]
    intent = "reschedule_appointment" if st.get("target") else "book_appointment"

    def r(body: str, **kw: Any) -> Reply:
        return _reply(ctx, body, "appointment", intent, result.confidence, **kw)

    if st.get("step") == "confirm":
        if _YES.search(text):
            return _commit_booking(ctx, intent, result)
        if _NO.search(text):
            memory.clear_flow(st)
            return r(t("declined", lang))
        return r(t("yes_or_no", lang))

    if st.get("step") == "pick":
        chosen = _pick(ctx, text)
        if chosen is not None:
            st["chosen"] = chosen.id
            st["step"] = "confirm"
            return r(
                t("confirm_booking", lang, slot=appts.describe(chosen, lang)), choices=["yes", "no"]
            )
        if not (result.entities.date or result.entities.period or result.entities.time):
            return r(t("pick_number", lang))

    dept = slots.get("department")
    if not dept:
        st["step"] = "department"
        return r(t("ask_department", lang), choices=["GP", "nurse", "blood test", "pharmacist"])
    if not slots.get("date"):
        st["step"] = "date"
        return r(t("ask_date", lang))

    day = date.fromisoformat(slots["date"])
    free = appts.free_slots(
        ctx.db,
        workspace_id=ctx.workspace.id,
        department=dept,
        day=day,
        period=slots.get("period"),
        not_before=slots.get("time"),
    )
    dept_name = name(DEPARTMENT_NAMES, dept, lang)
    if not free:
        slots.pop("date", None)
        slots.pop("time", None)
        st["step"] = "date"
        nxt = appts.next_free(ctx.db, workspace_id=ctx.workspace.id, department=dept)
        if nxt is None:
            esc_prefix = t("no_slots_at_all", lang, department=dept_name)
            return _handover(ctx, "appointment_issue", result, prefix=esc_prefix)
        return r(
            t(
                "no_slots",
                lang,
                department=dept_name,
                day=f"{day:%a %d %b}",
                next=appts.describe(nxt, lang),
            )
        )
    exact = [
        s
        for s in free
        if slots.get("time")
        and s.starts_at.astimezone(appts.tz()).strftime("%H:%M") == slots["time"]
    ]
    if exact:
        st["chosen"] = exact[0].id
        st["step"] = "confirm"
        return r(
            t("confirm_booking", lang, slot=appts.describe(exact[0], lang)), choices=["yes", "no"]
        )
    st["offered"] = [s.id for s in free]
    st["step"] = "pick"
    options = "\n".join(
        f"{i}. {s.starts_at.astimezone(appts.tz()):%H:%M} {s.clinician}"
        for i, s in enumerate(free, start=1)
    )
    return r(
        t("offer_slots", lang, department=dept_name, day=f"{day:%a %d %b}", options=options),
        choices=[str(i) for i in range(1, len(free) + 1)],
    )


def _pick(ctx: Context, text: str) -> AppointmentSlot | None:
    offered: list[int] = list(ctx.state.get("offered") or [])
    m = _NUMBER.match(text)
    slot_id: int | None = None
    if m and 1 <= int(m.group(1)) <= len(offered):
        slot_id = offered[int(m.group(1)) - 1]
    else:
        wanted = intents.extract_entities(text, today=ctx.today).time
        if wanted:
            for sid in offered:
                s = ctx.db.get(AppointmentSlot, sid)
                if s and s.starts_at.astimezone(appts.tz()).strftime("%H:%M") == wanted:
                    slot_id = sid
                    break
    return ctx.db.get(AppointmentSlot, slot_id) if slot_id else None


def _commit_booking(ctx: Context, intent: str, result: intents.IntentResult) -> Reply:
    lang = ctx.language
    st = ctx.state
    old = ctx.db.get(Appointment, st["target"]) if st.get("target") else None
    try:
        booked = appts.request(
            ctx.db,
            workspace_id=ctx.workspace.id,
            patient_id=ctx.user_id,
            slot_id=int(st["chosen"]),
            rescheduled_from=old,
        )
    except appts.SlotUnavailable:
        st["step"] = "pick"
        st.pop("chosen", None)
        slots = st["slots"]
        slots.pop("time", None)
        follow = _book(ctx, "", result)
        follow.text = t("slot_taken", lang) + "\n" + follow.text
        return follow
    except appts.NotAllowed:
        return _handover(ctx, "appointment_issue", result)
    memory.clear_flow(st)
    slot_text = appts.describe(booked.slot, lang)
    if old is not None:
        body = t(
            "rescheduled", lang, old=old.reference, ref=booked.appointment.reference, slot=slot_text
        )
    else:
        body = t("booked", lang, ref=booked.appointment.reference, slot=slot_text)
    return _reply(
        ctx,
        body,
        "appointment",
        intent,
        result.confidence,
        appointment=booked.appointment.reference,
    )


def _change(ctx: Context, text: str, result: intents.IntentResult) -> Reply:
    lang = ctx.language
    st = ctx.state
    flow = st["flow"]
    intent = "cancel_appointment" if flow == "cancel" else "reschedule_appointment"

    def r(body: str, **kw: Any) -> Reply:
        return _reply(ctx, body, "appointment", intent, result.confidence, **kw)

    if (
        flow == "reschedule"
        and st.get("target")
        and st.get("step") in ("department", "date", "pick", "confirm")
    ):
        return _book(ctx, text, result)

    if st.get("step") == "confirm_cancel":
        appt = ctx.db.get(Appointment, st.get("target"))
        if _YES.search(text) and appt is not None:
            try:
                appts.cancel(ctx.db, appt, actor_id=ctx.user_id)
            except appts.NotAllowed:
                return _handover(ctx, "appointment_issue", result)
            memory.clear_flow(st)
            return r(t("cancelled", lang, ref=appt.reference), appointment=appt.reference)
        if _NO.search(text):
            memory.clear_flow(st)
            return r(t("declined", lang))
        return r(t("yes_or_no", lang))

    items = appts.active_for_patient(ctx.db, workspace_id=ctx.workspace.id, patient_id=ctx.user_id)
    if not items:
        memory.clear_flow(st)
        return r(t("no_appointments", lang))

    target = None
    ref = result.entities.reference
    if ref:
        target = next((b for b in items if b.appointment.reference == ref), None)
        if target is None:
            return r(t("not_found_ref", lang))
    elif st.get("step") == "which":
        m = _NUMBER.match(text)
        candidates: list[int] = list(st.get("candidates") or [])
        if m and 1 <= int(m.group(1)) <= len(candidates):
            target = next(
                (b for b in items if b.appointment.id == candidates[int(m.group(1)) - 1]), None
            )
    elif len(items) == 1:
        target = items[0]

    if target is None:
        st["step"] = "which"
        st["candidates"] = [b.appointment.id for b in items]
        lines = "\n".join(
            f"{i}. {b.appointment.reference}: {appts.describe(b.slot, lang)}"
            for i, b in enumerate(items, start=1)
        )
        return r(
            t("which_appointment", lang, items=lines),
            choices=[str(i) for i in range(1, len(items) + 1)],
        )

    st["target"] = target.appointment.id
    if flow == "cancel":
        st["step"] = "confirm_cancel"
        return r(
            t(
                "confirm_cancel",
                lang,
                ref=target.appointment.reference,
                slot=appts.describe(target.slot, lang),
            ),
            choices=["yes", "no"],
        )
    # Reschedule: keep the department, ask for a new day (or use one already given).
    slots = st["slots"]
    slots["department"] = target.slot.department
    st["step"] = "date"
    intro = t(
        "reschedule_start",
        lang,
        ref=target.appointment.reference,
        slot=appts.describe(target.slot, lang),
    )
    follow = _book(ctx, "", result)
    follow.text = intro + "\n" + follow.text
    return follow


def find_appointment(db: Session, workspace_id: int, appointment_id: int) -> Appointment | None:
    return db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id, Appointment.workspace_id == workspace_id
        )
    )


def _llm_intent(ctx: Context, text: str, result: intents.IntentResult) -> intents.IntentResult:
    """Ask the model only when the rules are unsure, and accept only a valid, confident answer.

    Safety has already run; the model can never choose a safety outcome, and on any error the
    rules' result stands.
    """
    if not get_settings().intent_llm_fallback:
        return result
    client = build_client()
    if not client.configured:
        return result
    system = prompts.system_prompt(
        ctx.db,
        ctx.workspace.id,
        "intent_classification",
        practice=ctx.workspace.name,
        intents=", ".join(intents.INTENTS),
    )
    try:
        resp = client.complete(
            system,
            f"<message>{prompts.quote(text)}</message>",
            schema=prompts.INTENT_SCHEMA,
            max_tokens=60,
        )
        data = resp.json()
        intent, confidence = str(data["intent"]), float(data["confidence"])
    except (LLMError, KeyError, TypeError, ValueError):
        return result
    ctx.db.add(
        UsageRecord(
            workspace_id=ctx.workspace.id,
            kind="classify",
            provider=resp.provider,
            model=resp.model,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
        )
    )
    if intent not in intents.INTENTS or intent == "unknown" or confidence < 0.6:
        return result
    return intents.IntentResult(
        intent, round(min(confidence, 0.9), 3), ["llm"], result.entities, result.scores
    )


# Words that say what kind of question it is, not what it is about.
_QUESTION_WORDS = frozenset(
    {
        "please",
        "tell",
        "know",
        "need",
        "want",
        "like",
        "get",
        "help",
        "surgery",
        "practice",
        "time",
        "times",
        "day",
        "days",
        "much",
        "long",
        "many",
        "anything",
        "information",
        "info",
        "there",
        "today",
        "tomorrow",
        "ask",
        "find",
        "out",
        "hi",
        "hello",
        "thanks",
    }
)


def _uncovered(question: str, passages: list[dict[str, Any]]) -> list[str]:
    """Question words that appear in none of the retrieved passages.

    The extractive answerer quotes the best-matching sentences, so "opening hours for the
    dentist" would quote the surgery's hours. If a content word of the question is missing
    from every passage, the documents do not cover the question: hand over instead.
    """
    from app.answering.extractive import terms

    seen: set[str] = set()
    for p in passages:
        seen.update(terms(str(p.get("text", ""))))
        seen.update(terms(str(p.get("document_title", ""))))
    missing = []
    for term in terms(question):
        if term in _QUESTION_WORDS or len(term) < 3 or term.isdigit():
            continue
        if term not in seen and not any(s.startswith(term[:5]) for s in seen if len(term) >= 6):
            missing.append(term)
    return missing


def _llm_safety(ctx: Context, text: str, check: safety.SafetyResult) -> safety.SafetyResult:
    """Optional second opinion. It can only raise the level; any error keeps the rules' result."""
    if not get_settings().safety_llm_second_opinion:
        return check
    client = build_client()
    if not client.configured:
        return check
    system = prompts.system_prompt(
        ctx.db, ctx.workspace.id, "safety_second_opinion", practice=ctx.workspace.name
    )
    try:
        resp = client.complete(
            system,
            f"<message>{prompts.quote(text)}</message>",
            schema=prompts.SAFETY_SCHEMA,
            max_tokens=40,
        )
        level = str(resp.json()["level"])
    except (LLMError, KeyError, TypeError):
        return check
    ctx.db.add(
        UsageRecord(
            workspace_id=ctx.workspace.id,
            kind="classify",
            provider=resp.provider,
            model=resp.model,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
        )
    )
    # Only life-risk levels: measured on heldout-v2, the local model called 5 of 12 routine
    # messages "urgent" (docs/HEALTHCARE_SAFETY.md), while the rules already caught every
    # urgent case.
    if level in ("emergency", "self_harm"):
        return safety.SafetyResult(level=level, matched="model second opinion")  # type: ignore[arg-type]
    return check
