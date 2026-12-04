import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import strip_text

PaymentMethod = Literal["cash", "bkash", "nagad", "rocket", "bank", "other"]


class PaymentIn(BaseModel):
    """Money received from a customer."""

    party_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: PaymentMethod = "cash"
    # Leave empty for today. Earlier dates are allowed (recording yesterday's
    # collection); future dates are not.
    payment_date: date | None = None
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=255)

    _strip = field_validator("reference", "note", mode="before")(strip_text)

    @field_validator("reference", "note")
    @classmethod
    def blank_means_none(cls, value: str | None) -> str | None:
        return value or None


class PaymentOut(BaseModel):
    id: uuid.UUID
    party_id: uuid.UUID
    party_name: str
    direction: str
    method: str
    amount: Decimal
    payment_date: date
    reference: str | None
    note: str | None
    created_by_name: str
    created_at: datetime


class Aging(BaseModel):
    """How long the unpaid amounts have been owed, oldest invoices paid first."""

    days_0_30: Decimal
    days_31_60: Decimal
    days_61_90: Decimal
    days_over_90: Decimal


class BalanceOut(BaseModel):
    """A customer's baki. A negative balance means they paid in advance."""

    party_id: uuid.UUID
    party_name: str
    balance: Decimal
    credit_limit: Decimal | None
    available_credit: Decimal | None
    aging: Aging


class StatementLine(BaseModel):
    """One row of a customer's khata. Opening balance and invoices add; payments subtract."""

    entry_date: date
    kind: Literal["opening", "invoice", "payment"]
    description: str
    debit: Decimal
    credit: Decimal
    balance: Decimal


class DueOut(BaseModel):
    party_id: uuid.UUID
    name: str
    phone: str | None
    balance: Decimal
    credit_limit: Decimal | None
    over_limit: bool


class SupplierPaymentIn(BaseModel):
    """Money paid to a supplier."""

    party_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: PaymentMethod = "cash"
    payment_date: date | None = None
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=255)

    _strip = field_validator("reference", "note", mode="before")(strip_text)

    @field_validator("reference", "note")
    @classmethod
    def blank_means_none(cls, value: str | None) -> str | None:
        return value or None


class PayableOut(BaseModel):
    """What the business owes one supplier. Negative means we paid in advance."""

    party_id: uuid.UUID
    name: str
    phone: str | None
    balance: Decimal
