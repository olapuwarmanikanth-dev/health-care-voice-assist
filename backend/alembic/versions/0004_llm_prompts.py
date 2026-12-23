"""LLM layer: prompt versions, prompt test runs, more usage kinds

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_usage_records_kind"), "usage_records", type_="check")
    op.create_check_constraint(
        op.f("ck_usage_records_kind"),
        "usage_records",
        "kind IN ('embed', 'answer', 'rerank', 'classify', 'summary', 'prompt_test')",
    )
    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.Integer(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("variables", JSONB, nullable=False),
        sa.Column("required_phrases", JSONB, nullable=False),
        sa.Column("change_note", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("activated_at", TS, nullable=True),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'retired')", name=op.f("ck_prompt_versions_status")
        ),
        sa.UniqueConstraint(
            "workspace_id", "name", "version", name=op.f("uq_prompt_versions_name_version")
        ),
    )
    op.create_index(
        "uq_prompt_versions_one_active",
        "prompt_versions",
        ["workspace_id", "name"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "prompt_test_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "prompt_version_id",
            sa.Integer(),
            sa.ForeignKey("prompt_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("results", JSONB, nullable=False),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_prompt_test_runs_version", "prompt_test_runs", ["prompt_version_id"])


def downgrade() -> None:
    op.drop_table("prompt_test_runs")
    op.drop_table("prompt_versions")
    op.drop_constraint(op.f("ck_usage_records_kind"), "usage_records", type_="check")
    op.create_check_constraint(
        op.f("ck_usage_records_kind"), "usage_records", "kind IN ('embed', 'answer', 'rerank')"
    )
