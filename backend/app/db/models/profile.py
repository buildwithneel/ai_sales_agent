import uuid
from sqlalchemy import Column, String, DateTime, Boolean, Integer, Uuid, func, true as sa_true
from sqlalchemy.orm import relationship
from app.db.database import Base


class Profile(Base):
    __tablename__ = "profiles"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    email = Column(String(255), nullable=True, unique=True, index=True)
    full_name = Column(String(255), nullable=True)
    hashed_password = Column(String(255), nullable=True)  # Nullable for Supabase-auth users
    role = Column(String(50), nullable=False, default="sales_rep")  # "sales_rep" or "admin"
    subscription_tier = Column(String(50), nullable=False, default="Starter")  # "Starter", "Growth", or "Enterprise"
    must_change_password = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, server_default=sa_true(), default=True)
    token_version = Column(Integer, nullable=False, server_default="1", default=1)
    password_changed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    businesses = relationship(
        "Business",
        back_populates="owner",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
    # Audit logs must survive user deletion (WORM audit trail)
    activity_logs = relationship(
        "ActivityLog",
        back_populates="user",
        passive_deletes=True
    )
    notifications = relationship(
        "Notification",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
