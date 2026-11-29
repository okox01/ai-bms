import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import normalize_bd_phone, strip_text

PartyType = Literal["customer", "supplier", "both"]


class PartyCreate(BaseModel):
    """What the client sends to add a customer or supplier."""

    name: str = Field(min_length=1, max_length=200)
    party_type: PartyType = "customer"
    phone: str | None = None
    address: str | None = Field(default=None, max_length=300)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)

    _strip = field_validator("name", "phone", "address", mode="before")(strip_text)
    _phone = field_validator("phone")(normalize_bd_phone)

    @field_validator("address")
    @classmethod
    def blank_address_means_none(cls, value: str | None) -> str | None:
        return value or None


class PartyUpdate(BaseModel):
    """Only the fields sent are changed. Unknown fields are rejected."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    party_type: PartyType | None = None
    phone: str | None = None
    address: str | None = Field(default=None, max_length=300)
    credit_limit: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    is_active: bool | None = None

    _strip = field_validator("name", "phone", "address", mode="before")(strip_text)
    _phone = field_validator("phone")(normalize_bd_phone)

    @model_validator(mode="after")
    def required_fields_cannot_be_cleared(self) -> "PartyUpdate":
        for field in ("name", "party_type", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self


class PartyOut(BaseModel):
    id: uuid.UUID
    name: str
    party_type: str
    phone: str | None
    address: str | None
    credit_limit: Decimal | None
    is_active: bool
