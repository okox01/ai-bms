import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import normalize_bd_phone, strip_text

PartyType = Literal["customer", "supplier", "both"]


def opening_problem(party_type: str, receivable: Decimal, payable: Decimal) -> str | None:
    """Only customers can owe us, and we only owe suppliers. 'both' can have either."""
    if party_type == "supplier" and receivable > 0:
        return "A supplier cannot have an opening receivable."
    if party_type == "customer" and payable > 0:
        return "A customer cannot have an opening payable."
    return None


class OpeningBalance(BaseModel):
    """Dues from the old khata, before the business started using the app."""

    opening_receivable: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    opening_payable: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    # The date of the old balance; aging counts from here. Empty means today.
    opening_date: date | None = None


class PartyCreate(OpeningBalance):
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

    @model_validator(mode="after")
    def opening_matches_type(self) -> "PartyCreate":
        problem = opening_problem(self.party_type, self.opening_receivable, self.opening_payable)
        if problem:
            raise ValueError(problem)
        return self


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
    opening_receivable: Decimal
    opening_payable: Decimal
    opening_date: date | None
    is_active: bool
