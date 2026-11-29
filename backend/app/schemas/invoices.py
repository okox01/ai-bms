import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import strip_text
from app.schemas.payments import PaymentMethod


class InvoiceLineIn(BaseModel):
    """One product being sold, in any of its units."""

    product_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str | None = Field(default=None, max_length=30)

    _strip = field_validator("unit", mode="before")(strip_text)

    @field_validator("unit")
    @classmethod
    def blank_unit_means_base(cls, value: str | None) -> str | None:
        return value or None


class InvoiceCreate(BaseModel):
    """A sale. Prices come from the products; the client cannot send its own."""

    party_id: uuid.UUID
    items: list[InvoiceLineIn] = Field(min_length=1, max_length=100)
    discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=255)
    # Money handed over at the counter with this sale. The rest becomes baki.
    paid_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod = "cash"
    payment_reference: str | None = Field(default=None, max_length=100)

    _strip = field_validator("note", "payment_reference", mode="before")(strip_text)

    @model_validator(mode="after")
    def each_product_once(self) -> "InvoiceCreate":
        product_ids = [line.product_id for line in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Each product may appear only once; increase its quantity instead.")
        return self


class InvoiceCancel(BaseModel):
    """Why the invoice is being cancelled. Required, so every cancellation can be explained."""

    reason: str = Field(min_length=3, max_length=255)

    _strip = field_validator("reason", mode="before")(strip_text)


class InvoiceItemOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    unit_name: str
    unit_quantity: Decimal
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class InvoiceOut(BaseModel):
    id: uuid.UUID
    invoice_no: int
    party_id: uuid.UUID
    party_name: str
    invoice_date: date
    status: str
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    paid_at_sale: Decimal
    note: str | None
    created_by_name: str
    created_at: datetime
    cancelled_at: datetime | None
    cancelled_by_name: str | None
    cancel_reason: str | None
    items: list[InvoiceItemOut]


class InvoiceSummary(BaseModel):
    """One row of the invoice list (no line items)."""

    id: uuid.UUID
    invoice_no: int
    party_id: uuid.UUID
    party_name: str
    invoice_date: date
    status: str
    total: Decimal
