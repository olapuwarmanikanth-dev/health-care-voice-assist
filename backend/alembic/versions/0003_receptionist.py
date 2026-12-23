"""receptionist: sessions, events, escalations, appointment slots and appointments

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def _fk(column: str, target: str, ondelete: str, nullable: bool = False) -> sa.Column:
    return sa.Column(
        column, sa.Integer(), sa.ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def upgrade() -> None:
    op.create_table(
        "reception_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("workspace_id", "workspaces.id", "CASCADE"),
        _fk("user_id", "users.id", "CASCADE"),
        _fk("conversation_id", "conversations.id", "SET NULL", nullable=True),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.CheckConstraint(
            "language IN ('en', 'hi', 'te')", name=op.f("ck_reception_sessions_language")
        ),
    )
    op.create_index(
        "ix_reception_sessions_workspace_user", "reception_sessions", ["workspace_id", "user_id"]
    )
    op.create_index("ix_reception_sessions_expires_at", "reception_sessions", ["expires_at"])

    op.create_table(
        "reception_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("workspace_id", "workspaces.id", "CASCADE"),
        _fk("session_id", "reception_sessions.id", "SET NULL", nullable=True),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("language", sa.String(8), nullable=False),
        sa.Column("intent", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("safety_level", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint(
            "channel IN ('text', 'voice')", name=op.f("ck_reception_events_channel")
        ),
    )
    op.create_index(
        "ix_reception_events_workspace_created", "reception_events", ["workspace_id", "created_at"]
    )

    op.create_table(
        "escalations",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("workspace_id", "workspaces.id", "CASCADE"),
        _fk("session_id", "reception_sessions.id", "SET NULL", nullable=True),
        _fk("patient_id", "users.id", "CASCADE"),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        _fk("assigned_to", "users.id", "SET NULL", nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("resolved_at", TS, nullable=True),
        sa.CheckConstraint(
            "reason IN ('safety_emergency', 'safety_self_harm', 'safety_urgent', "
            "'patient_request', 'low_confidence', 'no_evidence', 'appointment_issue')",
            name=op.f("ck_escalations_reason"),
        ),
        sa.CheckConstraint(
            "priority IN ('emergency', 'high', 'normal')", name=op.f("ck_escalations_priority")
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'resolved')", name=op.f("ck_escalations_status")
        ),
    )
    op.create_index("ix_escalations_workspace_status", "escalations", ["workspace_id", "status"])

    op.create_table(
        "appointment_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        _fk("workspace_id", "workspaces.id", "CASCADE"),
        sa.Column("department", sa.String(16), nullable=False),
        sa.Column("clinician", sa.String(80), nullable=False),
        sa.Column("starts_at", TS, nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.CheckConstraint(
            "department IN ('gp', 'nurse', 'blood_test', 'pharmacist')",
            name=op.f("ck_appointment_slots_department"),
        ),
        sa.CheckConstraint(
            "duration_min BETWEEN 5 AND 120", name=op.f("ck_appointment_slots_duration")
        ),
        sa.UniqueConstraint(
            "workspace_id", "clinician", "starts_at", name=op.f("uq_slot_clinician_time")
        ),
    )
    op.create_index(
        "ix_appointment_slots_lookup",
        "appointment_slots",
        ["workspace_id", "department", "starts_at"],
    )

    op.create_table(
        "appointments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(16), nullable=False, unique=True),
        _fk("workspace_id", "workspaces.id", "CASCADE"),
        _fk("patient_id", "users.id", "CASCADE"),
        _fk("slot_id", "appointment_slots.id", "RESTRICT"),
        sa.Column("status", sa.String(16), nullable=False),
        _fk("rescheduled_from", "appointments.id", "SET NULL", nullable=True),
        _fk("decided_by", "users.id", "SET NULL", nullable=True),
        sa.Column("decision_note", sa.String(300), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "status IN ('requested', 'confirmed', 'rejected', 'cancelled')",
            name=op.f("ck_appointments_status"),
        ),
    )
    op.create_index(
        "uq_appointments_active_slot",
        "appointments",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('requested', 'confirmed')"),
    )
    op.create_index(
        "ix_appointments_workspace_patient", "appointments", ["workspace_id", "patient_id"]
    )


def downgrade() -> None:
    op.drop_table("appointments")
    op.drop_table("appointment_slots")
    op.drop_table("escalations")
    op.drop_table("reception_events")
    op.drop_table("reception_sessions")
