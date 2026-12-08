"""Add security hardening columns and auth/session tables.

Revision ID: 20261208_0002
Revises: 20261208_0001
Create Date: 2026-12-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261208_0002"
down_revision: Union[str, Sequence[str], None] = "20261208_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(table_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return table_name in inspector.get_table_names()


def _column_exists(table_name: str, col_name: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    if table_name not in inspector.get_table_names():
        return False
    return any(c["name"] == col_name for c in inspector.get_columns(table_name))


def upgrade() -> None:
    if _table_exists("profiles"):
        if not _column_exists("profiles", "is_active"):
            op.add_column(
                "profiles",
                sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            )
        if not _column_exists("profiles", "token_version"):
            op.add_column(
                "profiles",
                sa.Column("token_version", sa.Integer(), nullable=False, server_default="1"),
            )
        if not _column_exists("profiles", "password_changed_at"):
            op.add_column(
                "profiles",
                sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
            )

    if not _table_exists("revoked_tokens"):
        op.create_table(
            "revoked_tokens",
            sa.Column("jti", sa.String(length=128), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=True),
            sa.Column("token_type", sa.String(length=32), nullable=False, server_default="access"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("reason", sa.String(length=128), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("jti"),
        )
        op.create_index("ix_revoked_tokens_user_id", "revoked_tokens", ["user_id"])
        op.create_index("ix_revoked_tokens_expires_at", "revoked_tokens", ["expires_at"])

    if not _table_exists("refresh_sessions"):
        op.create_table(
            "refresh_sessions",
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("family_id", sa.String(length=64), nullable=False),
            sa.Column("token_hash", sa.String(length=128), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("token_hash", name="uq_refresh_sessions_token_hash"),
        )
        op.create_index("ix_refresh_sessions_user_id", "refresh_sessions", ["user_id"])
        op.create_index("ix_refresh_sessions_family_id", "refresh_sessions", ["family_id"])
        op.create_index("ix_refresh_sessions_expires_at", "refresh_sessions", ["expires_at"])

    if not _table_exists("login_throttles"):
        op.create_table(
            "login_throttles",
            sa.Column("key", sa.String(length=255), nullable=False),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("window_started_at", sa.Float(), nullable=False),
            sa.Column("locked_until", sa.Float(), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("key"),
        )
        op.create_index("ix_login_throttles_locked_until", "login_throttles", ["locked_until"])


def downgrade() -> None:
    if _table_exists("login_throttles"):
        op.drop_index("ix_login_throttles_locked_until", table_name="login_throttles")
        op.drop_table("login_throttles")

    if _table_exists("refresh_sessions"):
        op.drop_index("ix_refresh_sessions_expires_at", table_name="refresh_sessions")
        op.drop_index("ix_refresh_sessions_family_id", table_name="refresh_sessions")
        op.drop_index("ix_refresh_sessions_user_id", table_name="refresh_sessions")
        op.drop_table("refresh_sessions")

    if _table_exists("revoked_tokens"):
        op.drop_index("ix_revoked_tokens_expires_at", table_name="revoked_tokens")
        op.drop_index("ix_revoked_tokens_user_id", table_name="revoked_tokens")
        op.drop_table("revoked_tokens")

    if _table_exists("profiles"):
        for col in ("password_changed_at", "token_version", "is_active"):
            if _column_exists("profiles", col):
                op.drop_column("profiles", col)
