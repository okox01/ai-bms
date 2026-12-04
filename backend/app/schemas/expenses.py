import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import strip_text
from app.schemas.payments import PaymentMethod

ExpenseCategory = Literal[
    "rent",
    "salary",
    "transport",
    "utilities",
    "mobile_internet",
    "maintenance",
    "entertainment",
    "other",
]


class ExpenseIn(BaseModel):
    category: ExpenseCategory
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: PaymentMethod = "cash"
    # Leave empty for today. Earlier dates are allowed; future dates are not.
    expense_date: date | None = None
    note: str | None = Field(default=None, max_length=255)

    _strip = field_validator("note", mode="before")(strip_text)

    @field_validator("note")
    @classmethod
    def blank_means_none(cls, value: str | None) -> str | None:
        return value or None


class ExpenseOut(BaseModel):
    id: uuid.UUID
    category: str
    amount: Decimal
    method: str
    expense_date: date
    note: str | None
    created_by_name: str
    created_at: datetime


class ExpenseSummary(BaseModel):
    """Total spent in a date range, broken down by category."""

    date_from: date
    date_to: date
    total: Decimal
    by_category: dict[str, Decimal]
