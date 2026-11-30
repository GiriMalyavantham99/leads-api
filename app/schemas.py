"""Pydantic schemas and Canadian phone number normalization."""

from datetime import datetime
from enum import Enum
import re
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class LeadSource(str, Enum):
    WEBSITE = "website"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"
    PHONE = "phone"
    REFERRAL = "referral"


class LeadStatus(str, Enum):
    NEW = "new"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"


_NANP_PATTERN = re.compile(r"^[2-9][0-9]{2}[2-9][0-9]{6}$")


def normalize_canadian_phone(raw_phone: str) -> str:
    """Normalize messy Canadian/NANP phone numbers to E.164 (+1XXXXXXXXXX)."""
    if not isinstance(raw_phone, str) or not raw_phone.strip():
        raise ValueError("Phone number is required.")

    digits = re.sub(r"\D", "", raw_phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]

    if len(digits) != 10 or not _NANP_PATTERN.match(digits):
        raise ValueError(
            "Invalid Canadian phone number. Expected a 10-digit North American number "
            "(e.g., (416) 555-0199 or +1-416-555-0199)."
        )

    return f"+1{digits}"


class NoteEntry(BaseModel):
    """Single timestamped note attached to a lead."""

    text: str
    created_at: datetime
    kind: str = "agent"


class LeadCreate(BaseModel):
    """Request body for POST /api/leads."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=200)
    phone: str
    email: EmailStr | None = None
    source: LeadSource
    budget: float | None = Field(default=None, ge=0)
    looking_for: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("phone")
    @classmethod
    def validate_and_normalize_phone(cls, value: str) -> str:
        return normalize_canadian_phone(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr | None) -> str | None:
        return str(value).lower() if value is not None else None

    @field_validator("looking_for", "notes")
    @classmethod
    def empty_string_to_none(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value


class LeadUpdate(BaseModel):
    """Request body for PATCH /api/leads/:id."""

    model_config = ConfigDict(str_strip_whitespace=True)

    status: LeadStatus | None = None
    note: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "LeadUpdate":
        if self.status is None and self.note is None:
            raise ValueError("Provide at least one of 'status' or 'note' to update.")
        return self


class LeadRecord(BaseModel):
    """Normalized lead representation returned by endpoints."""

    id: UUID
    name: str
    phone: str
    email: str | None = None
    source: LeadSource
    budget: float | None = None
    looking_for: str | None = None
    status: LeadStatus
    notes: list[NoteEntry] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class LeadCreateResponse(BaseModel):
    """Response for POST /api/leads indicating whether an existing lead was merged."""

    lead: LeadRecord
    duplicate: bool = False


class LeadListResponse(BaseModel):
    """Paginated list response for GET /api/leads."""

    items: list[LeadRecord]
    total: int
    limit: int
    offset: int
    has_more: bool


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
