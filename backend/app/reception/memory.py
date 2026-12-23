"""Session memory: what the receptionist remembers during one conversation.

It holds only what the current task needs (the department, date and time being booked, the
appointment being changed, how many times it had to ask again). It is not a patient record:
it expires after ``reception_session_minutes`` of inactivity, and the patient can delete it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Conversation, ReceptionSession


def _now() -> datetime:
    return datetime.now(UTC)


def _expiry() -> datetime:
    return _now() + timedelta(minutes=get_settings().reception_session_minutes)


def get_or_create(
    db: Session, *, workspace_id: int, user_id: int, session_id: int | None, language: str
) -> ReceptionSession:
    """Continue the caller's own live session, or start a new one.

    A session id of another user, another workspace, or an expired session starts a new
    session instead (never an error that would reveal it exists).
    """
    if session_id is not None:
        found = db.scalar(
            select(ReceptionSession).where(
                ReceptionSession.id == session_id,
                ReceptionSession.workspace_id == workspace_id,
                ReceptionSession.user_id == user_id,
                ReceptionSession.expires_at > _now(),
            )
        )
        if found is not None:
            found.language = language
            found.expires_at = _expiry()
            found.updated_at = _now()
            return found
    conv = Conversation(workspace_id=workspace_id, user_id=user_id, title="Reception chat")
    db.add(conv)
    db.flush()
    session = ReceptionSession(
        workspace_id=workspace_id,
        user_id=user_id,
        conversation_id=conv.id,
        language=language,
        state={},
        expires_at=_expiry(),
    )
    db.add(session)
    db.flush()
    return session


def state(session: ReceptionSession) -> dict[str, Any]:
    return dict(session.state or {})


def save(session: ReceptionSession, new_state: dict[str, Any]) -> None:
    # Assign a new dict so SQLAlchemy sees the JSONB change.
    session.state = dict(new_state)


def clear_flow(st: dict[str, Any]) -> None:
    for key in ("flow", "step", "slots", "offered", "chosen", "target", "candidates"):
        st.pop(key, None)


def delete_own(db: Session, *, workspace_id: int, user_id: int, session_id: int) -> bool:
    """Delete a session and its conversation. Returns False if it is not the caller's."""
    session = db.scalar(
        select(ReceptionSession).where(
            ReceptionSession.id == session_id,
            ReceptionSession.workspace_id == workspace_id,
            ReceptionSession.user_id == user_id,
        )
    )
    if session is None:
        return False
    conv_id = session.conversation_id
    db.delete(session)
    if conv_id is not None:
        db.execute(delete(Conversation).where(Conversation.id == conv_id))
    return True


def purge_expired(db: Session) -> int:
    """Forget the working memory of expired sessions (the retention job calls this)."""
    rows = db.execute(
        delete(ReceptionSession).where(ReceptionSession.expires_at <= _now())
    ).rowcount  # type: ignore[attr-defined]
    return int(rows or 0)
