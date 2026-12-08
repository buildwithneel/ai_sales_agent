from datetime import datetime
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


ALLOWED_SALES_TONES = {"consultative", "direct", "advisory"}
ALLOWED_LANGUAGE_VALUES = {
    "english",
    "hindi",
    "gujarati",
    "marathi",
    "en",
    "hi",
    "gu",
    "mr",
    "en-us",
    "en-gb",
    "en-in",
    "hi-in",
    "gu-in",
    "mr-in",
}
_PHONE_RE = re.compile(r"^[+\d\s().-]{7,25}$")


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.replace("\x00", "").strip()
    return cleaned if cleaned else None


def _clean_str_list(values: Optional[List[str]], max_items: int = 25, max_len: int = 120) -> List[str]:
    if not values:
        return []
    cleaned: List[str] = []
    seen = set()
    for raw in values[:max_items]:
        if raw is None:
            continue
        item = str(raw).replace("\x00", "").strip()
        if not item:
            continue
        if len(item) > max_len:
            raise ValueError(f"List item exceeds maximum length of {max_len} characters.")
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


class BusinessOfferingItem(BaseModel):
    id: Optional[str] = Field(None, max_length=100)
    name: str = Field(..., min_length=1, max_length=150)
    type: Optional[str] = Field("product", max_length=50)
    description: Optional[str] = Field(None, max_length=2000)
    customer_problem: Optional[str] = Field(None, max_length=1000)
    usp: Optional[str] = Field(None, max_length=1000)
    pricing_model: Optional[str] = Field(None, max_length=100)
    price_range: Optional[str] = Field(None, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def validate_offering_name(cls, v: Any) -> str:
        cleaned = _clean_text(str(v) if v is not None else None)
        if not cleaned:
            raise ValueError("Offering name cannot be empty.")
        return cleaned

    @field_validator("id", "type", "description", "customer_problem", "usp", "pricing_model", "price_range", mode="before")
    @classmethod
    def clean_optional_fields(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(str(v))


class IdealCustomerSchema(BaseModel):
    company_sizes: List[str] = Field(default_factory=list)
    industries: List[str] = Field(default_factory=list)
    buyer_personas: List[str] = Field(default_factory=list)
    target_regions: List[str] = Field(default_factory=list)
    locations: List[str] = Field(default_factory=list)
    pain_points: List[str] = Field(default_factory=list)
    buying_triggers: List[str] = Field(default_factory=list)

    @field_validator(
        "company_sizes",
        "industries",
        "buyer_personas",
        "target_regions",
        "locations",
        "pain_points",
        "buying_triggers",
        mode="before",
    )
    @classmethod
    def sanitize_lists(cls, v: Any) -> List[str]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("Expected a list of strings.")
        return _clean_str_list(v, max_items=30, max_len=200)


class SalesPreferencesSchema(BaseModel):
    tone: str = Field("consultative", max_length=32)
    languages: List[str] = Field(default_factory=lambda: ["English"])
    primary_language: Optional[str] = Field("en-US", max_length=32)
    calling_preference: Optional[str] = Field("standard", max_length=32)
    follow_up_preference: Optional[str] = Field("alternate", max_length=32)
    business_hours_start: Optional[str] = Field("09:00", max_length=10)
    business_hours_end: Optional[str] = Field("18:00", max_length=10)
    timezone: Optional[str] = Field("Asia/Kolkata", max_length=64)

    @field_validator("tone", mode="before")
    @classmethod
    def validate_tone(cls, v: Any) -> str:
        cleaned = (_clean_text(str(v) if v is not None else None) or "consultative").lower()
        if cleaned not in ALLOWED_SALES_TONES:
            raise ValueError("Sales tone must be one of: consultative, direct, or advisory.")
        return cleaned

    @field_validator("languages", mode="before")
    @classmethod
    def validate_languages(cls, v: Any) -> List[str]:
        if v is None:
            return ["English"]
        if not isinstance(v, list):
            raise ValueError("languages must be a list.")
        cleaned = _clean_str_list(v, max_items=10, max_len=32)
        if not cleaned:
            return ["English"]
        for lang in cleaned:
            if lang.lower() not in ALLOWED_LANGUAGE_VALUES:
                raise ValueError(
                    f"Unsupported language '{lang}'. Supported languages: English, Hindi, Gujarati, Marathi."
                )
        return cleaned

    @field_validator("primary_language", mode="before")
    @classmethod
    def validate_primary_language(cls, v: Any) -> Optional[str]:
        cleaned = _clean_text(str(v) if v is not None else None)
        if cleaned and cleaned.lower() not in ALLOWED_LANGUAGE_VALUES:
            raise ValueError(
                f"Unsupported primary language '{cleaned}'. Supported languages: English, Hindi, Gujarati, Marathi."
            )
        return cleaned


def _validate_website_url(v: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(v)
    if cleaned is None:
        return None
    if len(cleaned) > 255:
        raise ValueError("Website URL must be 255 characters or fewer.")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc or "." not in parsed.netloc and "localhost" not in parsed.netloc:
        raise ValueError("Website must be a valid URL starting with http:// or https://.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("Website URL cannot contain spaces.")
    return cleaned


def _validate_phone(v: Optional[str]) -> Optional[str]:
    cleaned = _clean_text(v)
    if cleaned is None:
        return None
    if not _PHONE_RE.match(cleaned) or sum(c.isdigit() for c in cleaned) < 7:
        raise ValueError("Contact phone must be a valid phone number (at least 7 digits).")
    return cleaned


class BusinessBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Business name")
    industry: Optional[str] = Field(None, max_length=100, description="Industry sector")
    description: Optional[str] = Field(None, max_length=5000, description="Company overview or description")
    website: Optional[str] = Field(None, max_length=255, description="Website URL")
    location: Optional[str] = Field(None, max_length=255, description="Headquarters or location")
    contact_email: Optional[EmailStr] = Field(None, description="Primary contact email")
    contact_phone: Optional[str] = Field(None, max_length=50, description="Primary contact phone")
    calendly_url: Optional[str] = Field(None, max_length=500, description="Calendly booking URL")
    company_size: Optional[str] = Field(None, max_length=50, description="Company employee count tier")
    operating_regions: Optional[List[str]] = Field(None, description="Operating regions")
    products_services: Optional[List[BusinessOfferingItem]] = Field(None, max_length=20, description="Products or services offered")
    pricing_model: Optional[str] = Field(None, max_length=100, description="Primary pricing model")
    ideal_customer: Optional[IdealCustomerSchema] = Field(None, description="Ideal customer profile")
    sales_preferences: Optional[SalesPreferencesSchema] = Field(None, description="Sales tone and languages")
    additional_context: Optional[str] = Field(None, max_length=15000, description="Optional case studies or product notes")

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, v: Any) -> str:
        cleaned = _clean_text(str(v) if v is not None else None)
        if not cleaned:
            raise ValueError("Business name is required and cannot be blank.")
        if len(cleaned) > 255:
            raise ValueError("Business name must be 255 characters or fewer.")
        return cleaned

    @field_validator("industry", "description", "location", "company_size", "pricing_model", "additional_context", mode="before")
    @classmethod
    def clean_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(str(v))

    @field_validator("contact_email", mode="before")
    @classmethod
    def clean_email(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(str(v))

    @field_validator("website", mode="before")
    @classmethod
    def check_website(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_website_url(str(v))

    @field_validator("calendly_url", mode="before")
    @classmethod
    def check_calendly_url(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_website_url(str(v))

    @field_validator("contact_phone", mode="before")
    @classmethod
    def check_phone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_phone(str(v))

    @field_validator("operating_regions", mode="before")
    @classmethod
    def clean_regions(cls, v: Any) -> Optional[List[str]]:
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("operating_regions must be a list of strings.")
        return _clean_str_list(v, max_items=20, max_len=120)


class BusinessCreate(BusinessBase):
    pass


class BusinessUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    industry: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=5000)
    website: Optional[str] = Field(None, max_length=255)
    location: Optional[str] = Field(None, max_length=255)
    contact_email: Optional[EmailStr] = None
    contact_phone: Optional[str] = Field(None, max_length=50)
    calendly_url: Optional[str] = Field(None, max_length=500)
    company_size: Optional[str] = Field(None, max_length=50)
    operating_regions: Optional[List[str]] = None
    products_services: Optional[List[BusinessOfferingItem]] = Field(None, max_length=20)
    pricing_model: Optional[str] = Field(None, max_length=100)
    ideal_customer: Optional[IdealCustomerSchema] = None
    sales_preferences: Optional[SalesPreferencesSchema] = None
    additional_context: Optional[str] = Field(None, max_length=15000)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        cleaned = _clean_text(str(v))
        if not cleaned:
            raise ValueError("Business name cannot be blank.")
        return cleaned

    @field_validator("industry", "description", "location", "company_size", "pricing_model", "additional_context", mode="before")
    @classmethod
    def clean_strings(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(str(v))

    @field_validator("contact_email", mode="before")
    @classmethod
    def clean_email(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _clean_text(str(v))

    @field_validator("website", "calendly_url", mode="before")
    @classmethod
    def check_website(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_website_url(str(v))

    @field_validator("contact_phone", mode="before")
    @classmethod
    def check_phone(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        return _validate_phone(str(v))

    @field_validator("operating_regions", mode="before")
    @classmethod
    def clean_regions(cls, v: Any) -> Optional[List[str]]:
        if v is None:
            return None
        if not isinstance(v, list):
            raise ValueError("operating_regions must be a list of strings.")
        return _clean_str_list(v, max_items=20, max_len=120)


class BusinessResponse(BusinessBase):
    id: UUID
    owner_id: UUID
    analysis_status: str = "pending"
    analysis_result: Optional[Dict[str, Any]] = None
    analysis_error: Optional[str] = None
    analyzed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BusinessAnalysisStatusResponse(BaseModel):
    business_id: UUID
    analysis_status: str
    analysis_result: Optional[Dict[str, Any]] = None
    analysis_error: Optional[str] = None
    analyzed_at: Optional[datetime] = None
