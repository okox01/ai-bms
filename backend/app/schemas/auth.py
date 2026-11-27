import re
import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

# Bangladeshi mobile numbers: 01 + operator digit 3-9 + 8 digits,
# optionally written with the country code 88 or +88 in front.
BD_PHONE_PATTERN = re.compile(r"^(?:\+?88)?(01[3-9]\d{8})$")


class SignupRequest(BaseModel):
    """What a new business must send to sign up."""

    business_name: str = Field(min_length=2, max_length=200)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    phone: str | None = None
    password: str = Field(min_length=8, max_length=128)

    @field_validator("business_name", "full_name", "email", "phone", mode="before")
    @classmethod
    def strip_whitespace(cls, value):
        # Remove accidental spaces at the start/end. Never applied to passwords.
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


class SignupResponse(BaseModel):
    """What the API sends back after a successful signup. Never includes the password."""

    tenant_id: uuid.UUID
    tenant_name: str
    user_id: uuid.UUID
    email: EmailStr
    role: str


class LoginRequest(BaseModel):
    """What a user sends to log in."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    tenant_id: uuid.UUID | None = None  # only needed if the user belongs to several businesses

    @field_validator("email", mode="before")
    @classmethod
    def strip_email(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()


class TokenResponse(BaseModel):
    """What the API sends back after a successful login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds until the token expires
    tenant_id: uuid.UUID
    tenant_name: str
    role: str


class MeResponse(BaseModel):
    """The logged-in user and the business they are working in."""

    user_id: uuid.UUID
    email: EmailStr
    full_name: str
    tenant_id: uuid.UUID
    tenant_name: str
    role: str


class ChangePasswordRequest(BaseModel):
    """What a logged-in user sends to change their own password."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @model_validator(mode="after")
    def new_must_differ(self) -> "ChangePasswordRequest":
        if self.new_password == self.current_password:
            raise ValueError("The new password must be different from the current one.")
        return self
