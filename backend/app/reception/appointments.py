"""Appointment slots and requests (synthetic demonstration data only).

Rules:

* Availability comes only from ``appointment_slots``; the assistant never invents a time.
* A request is reported as sent only after the database commit succeeds. Until the reception
  team confirms it, its status is ``requested``, and the assistant says so.
* Double booking is impossible: the slot row is locked (``SELECT ... FOR UPDATE``) and a partial
  unique index allows one active appointment per slot, even if two requests race.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    ACTIVE_APPOINTMENT_STATUSES,
    Appointment,
    AppointmentSlot,
)
from app.reception.texts import DEPARTMENT_NAMES, name
from app.services import audit


class SlotUnavailable(Exception):
    """The slot is closed, in the past, or was just taken."""


class NotAllowed(Exception):
    """The appointment cannot change from its current status."""


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().practice_timezone)


def _now() -> datetime:
    return datetime.now(UTC)


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=tz())
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _is_free() -> ColumnElement[bool]:
    return ~exists().where(
        and_(
            Appointment.slot_id == AppointmentSlot.id,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
        )
    )


def free_slots(
    db: Session,
    *,
    workspace_id: int,
    department: str,
    day: date,
    period: str | None = None,
    not_before: str | None = None,
    limit: int = 5,
) -> list[AppointmentSlot]:
    start, end = local_day_bounds(day)
    rows = db.scalars(
        select(AppointmentSlot)
        .where(
            AppointmentSlot.workspace_id == workspace_id,
            AppointmentSlot.department == department,
            AppointmentSlot.is_open.is_(True),
            AppointmentSlot.starts_at >= max(start, _now()),
            AppointmentSlot.starts_at < end,
            _is_free(),
        )
        .order_by(AppointmentSlot.starts_at, AppointmentSlot.id)
    ).all()
    out = []
    for slot in rows:
        local = slot.starts_at.astimezone(tz())
        if period == "morning" and local.hour >= 12:
            continue
        if period == "afternoon" and not (12 <= local.hour < 17):
            continue
        if period == "evening" and local.hour < 17:
            continue
        if not_before and local.strftime("%H:%M") < not_before:
            continue
        out.append(slot)
    return out[:limit]


def next_free(db: Session, *, workspace_id: int, department: str) -> AppointmentSlot | None:
    horizon = _now() + timedelta(days=get_settings().booking_horizon_days)
    return db.scalar(
        select(AppointmentSlot)
        .where(
            AppointmentSlot.workspace_id == workspace_id,
            AppointmentSlot.department == department,
            AppointmentSlot.is_open.is_(True),
            AppointmentSlot.starts_at > _now(),
            AppointmentSlot.starts_at < horizon,
            _is_free(),
        )
        .order_by(AppointmentSlot.starts_at, AppointmentSlot.id)
        .limit(1)
    )


def describe(slot: AppointmentSlot, language: str) -> str:
    local = slot.starts_at.astimezone(tz())
    dept = name(DEPARTMENT_NAMES, slot.department, language)
    return f"{local:%a %d %b, %H:%M} with {slot.clinician} ({dept})"


def _new_reference(db: Session) -> str:
    while True:
        ref = f"APT-{secrets.randbelow(900_000) + 100_000}"
        if db.scalar(select(Appointment.id).where(Appointment.reference == ref)) is None:
            return ref


@dataclass
class Booked:
    appointment: Appointment
    slot: AppointmentSlot


def request(
    db: Session,
    *,
    workspace_id: int,
    patient_id: int,
    slot_id: int,
    rescheduled_from: Appointment | None = None,
) -> Booked:
    """Create a ``requested`` appointment for a free slot, inside a savepoint.

    When ``rescheduled_from`` is given, the old appointment is cancelled in the same
    transaction, and only if the new request succeeds.
    """
    with db.begin_nested():
        slot = db.scalar(
            select(AppointmentSlot)
            .where(AppointmentSlot.id == slot_id, AppointmentSlot.workspace_id == workspace_id)
            .with_for_update()
        )
        if slot is None or not slot.is_open or slot.starts_at <= _now():
            raise SlotUnavailable
        taken = db.scalar(
            select(Appointment.id).where(
                Appointment.slot_id == slot.id,
                Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            )
        )
        if taken is not None:
            raise SlotUnavailable
        appt = Appointment(
            reference=_new_reference(db),
            workspace_id=workspace_id,
            patient_id=patient_id,
            slot_id=slot.id,
            status="requested",
            rescheduled_from=rescheduled_from.id if rescheduled_from else None,
        )
        db.add(appt)
        if rescheduled_from is not None:
            if rescheduled_from.status not in ACTIVE_APPOINTMENT_STATUSES:
                raise NotAllowed
            rescheduled_from.status = "cancelled"
            rescheduled_from.updated_at = _now()
        try:
            db.flush()
        except IntegrityError as exc:
            raise SlotUnavailable from exc
    audit.record(
        db,
        workspace_id=workspace_id,
        actor_id=patient_id,
        action="appointment.reschedule" if rescheduled_from else "appointment.request",
        entity_type="appointment",
        entity_id=str(appt.id),
        details={"reference": appt.reference, "slot_id": slot.id},
    )
    return Booked(appt, slot)


def active_for_patient(db: Session, *, workspace_id: int, patient_id: int) -> list[Booked]:
    rows = db.execute(
        select(Appointment, AppointmentSlot)
        .join(AppointmentSlot, AppointmentSlot.id == Appointment.slot_id)
        .where(
            Appointment.workspace_id == workspace_id,
            Appointment.patient_id == patient_id,
            Appointment.status.in_(ACTIVE_APPOINTMENT_STATUSES),
            AppointmentSlot.starts_at > _now(),
        )
        .order_by(AppointmentSlot.starts_at)
    ).all()
    return [Booked(a, s) for a, s in rows]


def cancel(db: Session, appt: Appointment, *, actor_id: int) -> None:
    if appt.status not in ACTIVE_APPOINTMENT_STATUSES:
        raise NotAllowed
    appt.status = "cancelled"
    appt.updated_at = _now()
    audit.record(
        db,
        workspace_id=appt.workspace_id,
        actor_id=actor_id,
        action="appointment.cancel",
        entity_type="appointment",
        entity_id=str(appt.id),
        details={"reference": appt.reference},
    )


def decide(
    db: Session, appt: Appointment, *, actor_id: int, decision: str, note: str | None
) -> None:
    """Receptionist decision on a request: ``confirmed`` or ``rejected``."""
    if appt.status != "requested" or decision not in ("confirmed", "rejected"):
        raise NotAllowed
    appt.status = decision
    appt.decided_by = actor_id
    appt.decision_note = note
    appt.updated_at = _now()
    audit.record(
        db,
        workspace_id=appt.workspace_id,
        actor_id=actor_id,
        action=f"appointment.{decision}",
        entity_type="appointment",
        entity_id=str(appt.id),
        details={"reference": appt.reference},
    )
