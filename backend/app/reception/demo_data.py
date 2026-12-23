"""Synthetic demo practice: Riverside Health Centre (fictional).

Every person, clinician and time below is invented. No real patient data is used anywhere in
this project.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import AppointmentSlot, Membership, User, Workspace
from app.reception.appointments import tz
from app.services.workspaces import create_workspace

PRACTICE_SLUG = "riverside"
PRACTICE_NAME = "Riverside Health Centre (fictional)"

PRACTICE_USERS = [
    # email, full name, role (admin = practice manager, editor = receptionist, reader = patient)
    ("manager@riverside.local", "Rita Manager (fictional)", "admin"),
    ("reception@riverside.local", "Ravi Reception (fictional)", "editor"),
    ("patient@riverside.local", "Pat Example (fictional)", "reader"),
    ("patient2@riverside.local", "Sam Sample (fictional)", "reader"),
]

# department, clinician, (start hour, end hour) blocks, minutes per slot
CLINICS = [
    ("gp", "Dr Asha Rao", [(9, 12), (14, 17)], 15),
    ("gp", "Dr Tom Hughes", [(9, 12), (14, 16)], 15),
    ("nurse", "Nurse Priya Shah", [(9, 12), (13, 16)], 20),
    ("blood_test", "HCA Ben Cole", [(8, 11)], 10),
    ("pharmacist", "Pharmacist Mei Lin", [(10, 12), (14, 16)], 20),
]


def seed_practice(
    db: Session, password: str, *, start: date | None = None, days: int = 14
) -> Workspace:
    """Create the practice, its users and two weeks of weekday slots. Safe to run again."""
    users: dict[str, User] = {}
    for email, full_name, _ in PRACTICE_USERS:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, full_name=full_name, password_hash=hash_password(password))
            db.add(user)
        users[email] = user
    db.flush()

    ws = db.scalar(select(Workspace).where(Workspace.slug == PRACTICE_SLUG))
    if ws is None:
        ws = create_workspace(
            db, slug=PRACTICE_SLUG, name=PRACTICE_NAME, owner_id=users[PRACTICE_USERS[0][0]].id
        )
        db.flush()
    for email, _, role in PRACTICE_USERS:
        m = db.scalar(
            select(Membership).where(
                Membership.user_id == users[email].id, Membership.workspace_id == ws.id
            )
        )
        if m is None:
            db.add(Membership(user_id=users[email].id, workspace_id=ws.id, role=role))
        else:
            m.role = role
    db.flush()
    add_slots(db, ws.id, start=start or date.today(), days=days)
    return ws


def add_slots(db: Session, workspace_id: int, *, start: date, days: int) -> int:
    existing = set(
        db.execute(
            select(AppointmentSlot.clinician, AppointmentSlot.starts_at).where(
                AppointmentSlot.workspace_id == workspace_id
            )
        ).all()
    )
    added = 0
    zone = tz()
    for offset in range(days):
        day = start + timedelta(days=offset)
        if day.weekday() >= 5:
            continue
        for department, clinician, blocks, minutes in CLINICS:
            for begin, end in blocks:
                at = datetime.combine(day, time(begin), tzinfo=zone)
                stop = datetime.combine(day, time(end), tzinfo=zone)
                while at < stop:
                    if (clinician, at) not in existing:
                        db.add(
                            AppointmentSlot(
                                workspace_id=workspace_id,
                                department=department,
                                clinician=clinician,
                                starts_at=at,
                                duration_min=minutes,
                                is_open=True,
                            )
                        )
                        added += 1
                    at += timedelta(minutes=minutes)
    db.flush()
    return added


PACK_DIR = Path(__file__).resolve().parents[3] / "sample_data" / "gp_practice"
PRACTICE_DOCS = [
    # file, title (all patients may read them)
    ("opening-hours.md", "Opening Hours"),
    ("appointments-policy.md", "Appointments Policy"),
    ("prescriptions.md", "Repeat Prescriptions"),
    ("test-results.md", "Test Results"),
    ("referrals.md", "Referrals"),
    ("contact-and-registration.md", "Contact and Registration"),
    ("clinics-and-services.md", "Clinics and Services"),
    ("admin-requests.txt", "Administrative Requests"),
]


def seed_practice_documents(db: Session, ws: Workspace) -> int:
    """Queue the practice's approved documents once; returns how many were queued."""
    from app.db.models import Document
    from app.ingest import service as ingest

    manager = db.scalar(select(User).where(User.email == PRACTICE_USERS[0][0]))
    assert manager is not None
    queued = 0
    for filename, title in PRACTICE_DOCS:
        exists = db.scalar(
            select(Document.id).where(
                Document.workspace_id == ws.id,
                Document.title == title,
                Document.deleted_at.is_(None),
            )
        )
        if exists is not None:
            continue
        ingest.upload_document(
            db,
            workspace_id=ws.id,
            user_id=manager.id,
            upload=ingest.Upload(filename=filename, data=(PACK_DIR / filename).read_bytes()),
            title=title,
            access_level="all_members",
        )
        queued += 1
    return queued
