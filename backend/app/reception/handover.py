"""Human handover: put a conversation in the reception team's queue with a short summary."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Escalation, Message, ReceptionSession
from app.services import audit

PRIORITY_FOR_REASON = {
    "safety_emergency": "emergency",
    "safety_self_harm": "emergency",
    "safety_urgent": "high",
    "patient_request": "normal",
    "low_confidence": "normal",
    "no_evidence": "normal",
    "appointment_issue": "normal",
}

REASON_TEXT = {
    "safety_emergency": "Possible emergency described; 999 advice given.",
    "safety_self_harm": "Possible self-harm or suicide risk; 999 and Samaritans advice given.",
    "safety_urgent": "Urgent concern described; NHS 111 advice given.",
    "patient_request": "Patient asked to speak to a person.",
    "low_confidence": "The assistant could not understand the request after asking twice.",
    "no_evidence": "The approved information does not answer the question.",
    "appointment_issue": "An appointment problem the assistant could not resolve.",
}


def reference(escalation: Escalation) -> str:
    return f"ESC-{escalation.id:05d}"


def _recent_patient_messages(db: Session, session: ReceptionSession, limit: int = 3) -> list[str]:
    if session.conversation_id is None:
        return []
    rows = db.scalars(
        select(Message.content)
        .where(Message.conversation_id == session.conversation_id, Message.role == "user")
        .order_by(Message.id.desc())
        .limit(limit)
    ).all()
    return [r[:300] for r in reversed(rows)]


def summarise(
    db: Session, session: ReceptionSession, reason: str, extra: dict[str, Any] | None = None
) -> str:
    lines = [REASON_TEXT[reason], f"Language: {session.language}."]
    st = session.state or {}
    if st.get("flow"):
        lines.append(f"Task in progress: {st['flow']} ({st.get('step', '')}).")
    slots = st.get("slots") or {}
    if slots:
        lines.append("Details given: " + ", ".join(f"{k}={v}" for k, v in sorted(slots.items())))
    for k, v in (extra or {}).items():
        lines.append(f"{k}: {v}")
    recent = _recent_patient_messages(db, session)
    if recent:
        lines.append("Patient's latest messages:")
        lines.extend(f"- {m}" for m in recent)
    ai = _ai_summary(db, session)
    if ai:
        lines.append(f"AI summary (check before acting): {ai}")
    return "\n".join(lines)


def _ai_summary(db: Session, session: ReceptionSession) -> str | None:
    """Optional two-sentence summary from the configured LLM; None when unavailable."""
    from app.core.config import get_settings
    from app.db.models import UsageRecord
    from app.llm import LLMError, build_client
    from app.reception import prompts

    if not get_settings().llm_providers or session.conversation_id is None:
        return None
    client = build_client()
    if not client.configured:
        return None
    rows = db.execute(
        select(Message.role, Message.content)
        .where(Message.conversation_id == session.conversation_id)
        .order_by(Message.id.desc())
        .limit(8)
    ).all()
    convo = "\n".join(
        f"{'patient' if r == 'user' else 'assistant'}: {prompts.quote(c[:400])}"
        for r, c in reversed(rows)
    )
    system = prompts.system_prompt(
        db, session.workspace_id, "conversation_summary", practice="the practice"
    )
    try:
        resp = client.complete(system, f"<conversation>\n{convo}\n</conversation>", max_tokens=150)
    except LLMError:
        return None
    db.add(
        UsageRecord(
            workspace_id=session.workspace_id,
            kind="summary",
            provider=resp.provider,
            model=resp.model,
            input_tokens=resp.input_tokens,
            output_tokens=resp.output_tokens,
        )
    )
    return resp.text.strip()[:600] or None


def escalate(
    db: Session,
    *,
    session: ReceptionSession,
    reason: str,
    extra: dict[str, Any] | None = None,
) -> Escalation:
    """Create an escalation, or reuse this session's open one with the same reason."""
    existing = db.scalar(
        select(Escalation).where(
            Escalation.session_id == session.id,
            Escalation.reason == reason,
            Escalation.status != "resolved",
        )
    )
    if existing is not None:
        existing.summary = summarise(db, session, reason, extra)
        return existing
    esc = Escalation(
        workspace_id=session.workspace_id,
        session_id=session.id,
        patient_id=session.user_id,
        reason=reason,
        priority=PRIORITY_FOR_REASON[reason],
        summary=summarise(db, session, reason, extra),
        status="open",
    )
    db.add(esc)
    db.flush()
    audit.record(
        db,
        workspace_id=session.workspace_id,
        actor_id=session.user_id,
        action="escalation.create",
        entity_type="escalation",
        entity_id=str(esc.id),
        details={"reason": reason, "priority": esc.priority},
    )
    return esc
