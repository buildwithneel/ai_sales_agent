import os
import uuid
from sqlalchemy import Column, String, Text, DateTime, Uuid, ForeignKey, func, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from app.db.database import Base

JSONType = JSON().with_variant(JSONB, "postgresql")


class Business(Base):
    __tablename__ = "businesses"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_id = Column(
        Uuid,
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    name = Column(String(255), nullable=False)
    industry = Column(String(100), nullable=True)
    description = Column(Text, nullable=True)
    website = Column(String(255), nullable=True)
    location = Column(String(255), nullable=True)
    contact_email = Column(String(255), nullable=True)
    contact_phone = Column(String(50), nullable=True)
    calendly_url = Column(String(500), nullable=True, default=os.getenv("DEFAULT_CALENDLY_URL", "https://calendly.com/meghrana2007/30min"))

    # Extended Business Registration & Onboarding Fields
    company_size = Column(String(50), nullable=True)
    operating_regions = Column(JSONType, nullable=True)
    products_services = Column(JSONType, nullable=True)
    pricing_model = Column(String(100), nullable=True)
    ideal_customer = Column(JSONType, nullable=True)
    sales_preferences = Column(JSONType, nullable=True)
    additional_context = Column(Text, nullable=True)

    # Background AI Business Analysis Status & Result
    analysis_status = Column(String(32), nullable=False, server_default="pending", default="pending")
    analysis_result = Column(JSONType, nullable=True)
    analysis_error = Column(Text, nullable=True)
    analyzed_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    owner = relationship("Profile", back_populates="businesses")
    leads = relationship(
        "Lead",
        back_populates="business",
        cascade="all, delete-orphan",
        passive_deletes=True
    )
