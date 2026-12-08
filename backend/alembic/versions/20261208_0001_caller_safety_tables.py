"""Create caller safety and AI guardrail tables.

Revision ID: 20261208_0001
Revises:
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def _table_exists(table_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return table_name in inspector.get_table_names()


def upgrade() -> None:
    json_type = _json_type()

    if not _table_exists("caller_safety_settings"):
        op.create_table(
            "caller_safety_settings",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("business_id", sa.Uuid(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("monitor_caller", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("monitor_agent", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("supported_languages", json_type, nullable=False),
            sa.Column("warning_threshold", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("block_threshold", sa.Integer(), nullable=False, server_default="2"),
            sa.Column("strike_window_days", sa.Integer(), nullable=False, server_default="30"),
            sa.Column("default_block_hours", sa.Integer(), nullable=False, server_default="24"),
            sa.Column("min_confidence", sa.Float(), nullable=False, server_default="0.85"),
            sa.Column("severe_threat_immediate_block", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("updated_by", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["updated_by"], ["profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", name="uq_caller_safety_settings_business_id"),
        )
        op.create_index("ix_caller_safety_settings_business_id", "caller_safety_settings", ["business_id"], unique=True)

    if not _table_exists("caller_violations"):
        op.create_table(
            "caller_violations",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("business_id", sa.Uuid(), nullable=False),
            sa.Column("call_id", sa.Uuid(), nullable=True),
            sa.Column("lead_id", sa.Uuid(), nullable=True),
            sa.Column("call_session_ref", sa.String(length=255), nullable=True),
            sa.Column("caller_phone", sa.String(length=50), nullable=True),
            sa.Column("speaker", sa.String(length=32), nullable=False),
            sa.Column("speaker_confidence", sa.Float(), nullable=True),
            sa.Column("incident_type", sa.String(length=32), nullable=False, server_default="caller_violation"),
            sa.Column("language", sa.String(length=32), nullable=False, server_default="en"),
            sa.Column("category", sa.String(length=64), nullable=False),
            sa.Column("target", sa.String(length=64), nullable=True),
            sa.Column("severity", sa.String(length=32), nullable=False, server_default="low"),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="0.0"),
            sa.Column("is_quoted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_negated", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_targeted", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("matched_terms", json_type, nullable=False),
            sa.Column("transcript_excerpt", sa.Text(), nullable=False),
            sa.Column("normalized_excerpt", sa.Text(), nullable=True),
            sa.Column("context_window", json_type, nullable=True),
            sa.Column("evidence", sa.Text(), nullable=True),
            sa.Column("recommended_action", sa.String(length=64), nullable=False, server_default="none"),
            sa.Column("enforcement_action", sa.String(length=64), nullable=False, server_default="none"),
            sa.Column("strike_status", sa.String(length=32), nullable=False, server_default="none"),
            sa.Column("review_status", sa.String(length=32), nullable=False, server_default="pending"),
            sa.Column("reviewed_by", sa.Uuid(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("review_reason", sa.Text(), nullable=True),
            sa.Column("dedupe_key", sa.String(length=255), nullable=True),
            sa.Column("episode_key", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["lead_id"], ["leads.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["reviewed_by"], ["profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", "dedupe_key", name="uq_caller_violations_biz_dedupe"),
        )
        op.create_index("ix_caller_violations_biz_created", "caller_violations", ["business_id", "created_at"])
        op.create_index("ix_caller_violations_biz_call", "caller_violations", ["business_id", "call_id"])
        op.create_index("ix_caller_violations_biz_phone_created", "caller_violations", ["business_id", "caller_phone", "created_at"])
        op.create_index("ix_caller_violations_biz_review_created", "caller_violations", ["business_id", "review_status", "created_at"])

    if not _table_exists("caller_safety_strikes"):
        op.create_table(
            "caller_safety_strikes",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("business_id", sa.Uuid(), nullable=False),
            sa.Column("violation_id", sa.Uuid(), nullable=False),
            sa.Column("caller_phone", sa.String(length=50), nullable=False),
            sa.Column("call_id", sa.Uuid(), nullable=True),
            sa.Column("strike_number", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("severity", sa.String(length=32), nullable=False, server_default="high"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
            sa.Column("issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_by", sa.Uuid(), nullable=True),
            sa.Column("revoke_reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["violation_id"], ["caller_violations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["revoked_by"], ["profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("violation_id", name="uq_caller_safety_strikes_violation_id"),
        )
        op.create_index("ix_caller_safety_strikes_biz_phone_status", "caller_safety_strikes", ["business_id", "caller_phone", "status"])
        op.create_index("ix_caller_safety_strikes_biz_phone_issued", "caller_safety_strikes", ["business_id", "caller_phone", "issued_at"])
        op.create_index("ix_caller_safety_strikes_biz_created", "caller_safety_strikes", ["business_id", "created_at"])

    if not _table_exists("caller_blocklist"):
        op.create_table(
            "caller_blocklist",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("business_id", sa.Uuid(), nullable=False),
            sa.Column("caller_phone", sa.String(length=50), nullable=False),
            sa.Column("block_type", sa.String(length=32), nullable=False, server_default="temporary"),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
            sa.Column("source", sa.String(length=32), nullable=False, server_default="automatic"),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("violation_id", sa.Uuid(), nullable=True),
            sa.Column("created_by", sa.Uuid(), nullable=True),
            sa.Column("blocked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_by", sa.Uuid(), nullable=True),
            sa.Column("revoke_reason", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["violation_id"], ["caller_violations.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["created_by"], ["profiles.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["revoked_by"], ["profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_caller_blocklist_biz_phone_status", "caller_blocklist", ["business_id", "caller_phone", "status"])
        op.create_index("ix_caller_blocklist_biz_status_created", "caller_blocklist", ["business_id", "status", "created_at"])
        op.create_index("ix_caller_blocklist_biz_created", "caller_blocklist", ["business_id", "created_at"])
        op.create_index(
            "uq_caller_blocklist_active_phone",
            "caller_blocklist",
            ["business_id", "caller_phone"],
            unique=True,
            sqlite_where=sa.text("status = 'active'"),
            postgresql_where=sa.text("status = 'active'"),
        )

    if not _table_exists("caller_safety_events"):
        op.create_table(
            "caller_safety_events",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("business_id", sa.Uuid(), nullable=False),
            sa.Column("call_id", sa.Uuid(), nullable=True),
            sa.Column("violation_id", sa.Uuid(), nullable=True),
            sa.Column("block_id", sa.Uuid(), nullable=True),
            sa.Column("actor_id", sa.Uuid(), nullable=True),
            sa.Column("caller_phone", sa.String(length=50), nullable=True),
            sa.Column("event_type", sa.String(length=64), nullable=False),
            sa.Column("details", json_type, nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["violation_id"], ["caller_violations.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["block_id"], ["caller_blocklist.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["actor_id"], ["profiles.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_caller_safety_events_biz_created", "caller_safety_events", ["business_id", "created_at"])
        op.create_index("ix_caller_safety_events_biz_call", "caller_safety_events", ["business_id", "call_id"])


def downgrade() -> None:
    op.drop_index("ix_caller_safety_events_biz_call", table_name="caller_safety_events")
    op.drop_index("ix_caller_safety_events_biz_created", table_name="caller_safety_events")
    op.drop_table("caller_safety_events")

    op.drop_index("uq_caller_blocklist_active_phone", table_name="caller_blocklist")
    op.drop_index("ix_caller_blocklist_biz_created", table_name="caller_blocklist")
    op.drop_index("ix_caller_blocklist_biz_status_created", table_name="caller_blocklist")
    op.drop_index("ix_caller_blocklist_biz_phone_status", table_name="caller_blocklist")
    op.drop_table("caller_blocklist")

    op.drop_index("ix_caller_safety_strikes_biz_created", table_name="caller_safety_strikes")
    op.drop_index("ix_caller_safety_strikes_biz_phone_issued", table_name="caller_safety_strikes")
    op.drop_index("ix_caller_safety_strikes_biz_phone_status", table_name="caller_safety_strikes")
    op.drop_table("caller_safety_strikes")

    op.drop_index("ix_caller_violations_biz_review_created", table_name="caller_violations")
    op.drop_index("ix_caller_violations_biz_phone_created", table_name="caller_violations")
    op.drop_index("ix_caller_violations_biz_call", table_name="caller_violations")
    op.drop_index("ix_caller_violations_biz_created", table_name="caller_violations")
    op.drop_table("caller_violations")

    op.drop_index("ix_caller_safety_settings_business_id", table_name="caller_safety_settings")
    op.drop_table("caller_safety_settings")
