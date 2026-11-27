import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.auth import BD_PHONE_PATTERN


class TeamMember(BaseModel):
    """One person in the business, as shown on the team page."""

    user_id: uuid.UUID
    full_name: str
    email: EmailStr
    role: str


class AddMemberRequest(BaseModel):
    """What an owner sends to add an employee to their business."""

    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str | None = None
    # "owner" is deliberately not allowed: handing over ownership is a separate,
    # more sensitive action than hiring staff.
    role: Literal["manager", "sales"]
    # Only used when this email has no account yet. The employee should change it.
    temporary_password: str = Field(min_length=8, max_length=128)

    @field_validator("full_name", "email", "phone", mode="before")
    @classmethod
    def strip_whitespace(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("phone")
    @classmethod
    def normalize_bd_phone(cls, value: str | None) -> str | None:
        if not value:
            return None
        compact = value.replace(" ", "").replace("-", "")
        match = BD_PHONE_PATTERN.match(compact)
        if match is None:
            raise ValueError("must be a valid Bangladeshi mobile number, e.g. 01712345678")
        return "+88" + match.group(1)
