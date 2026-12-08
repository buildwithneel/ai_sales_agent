"""Database models for JWT revocation, refresh session rotation, and shared login throttling."""

import uuid
from sqlalchemy import Column, DateTime, Float, ForeignKey, Index, Integer, String, Uuid, func
from app.db.database import Base


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    jti = Column(String(128), primary_key=True)
    user_id = Column(Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=True, index=True)
    token_type = Column(String(32), nullable=False, default="access")
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    reason = Column(String(128), nullable=True)


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid, ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    family_id = Column(String(64), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LoginThrottle(Base):
    __tablename__ = "login_throttles"

    key = Column(String(255), primary_key=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    window_started_at = Column(Float, nullable=False)
    locked_until = Column(Float, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_login_throttles_locked_until", "locked_until"),
    )
