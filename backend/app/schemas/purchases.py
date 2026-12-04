import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import strip_text
from app.schemas.payments import PaymentMethod


class PurchaseLineIn(BaseModel):
    """One line of the supplier's bill, exactly as printed: '2 carton at 5,400'."""

    product_id: uuid.UUID
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str | None = Field(default=None, max_length=30)
    # Price for ONE of the unit above (one carton), as the supplier charged it.
    price_per_unit: Decimal = Field(ge=0, max_digits=14, decimal_places=2)

    _strip = field_validator("unit", mode="before")(strip_text)

    @field_validator("unit")
    @classmethod
    def blank_unit_means_base(cls, value: str | None) -> str | None:
        return value or None


class PurchaseCreate(BaseModel):
    """A supplier's bill being entered. Unlike invoices, the prices come from the bill."""

    party_id: uuid.UUID
    supplier_bill_no: str | None = Field(default=None, max_length=50)
    items: list[PurchaseLineIn] = Field(min_length=1, max_length=100)
    discount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=255)
    # Money handed to the supplier at delivery. The rest is owed to them.
    paid_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    payment_method: PaymentMethod = "cash"
    payment_reference: str | None = Field(default=None, max_length=100)

    _strip = field_validator("supplier_bill_no", "note", "payment_reference", mode="before")(
        strip_text
    )

    @field_validator("supplier_bill_no", "note", "payment_reference")
    @classmethod
    def blank_means_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def each_product_once(self) -> "PurchaseCreate":
        product_ids = [line.product_id for line in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError("Each product may appear only once; increase its quantity instead.")
        return self


class PurchaseItemOut(BaseModel):
    product_id: uuid.UUID
    product_name: str
    unit_name: str
    unit_quantity: Decimal
    price_per_unit: Decimal
    line_total: Decimal
    quantity: Decimal


class PurchaseOut(BaseModel):
    id: uuid.UUID
    purchase_no: int
    party_id: uuid.UUID
    party_name: str
    supplier_bill_no: str | None
    purchase_date: date
    status: str
    subtotal: Decimal
    discount: Decimal
    total: Decimal
    paid_at_purchase: Decimal
    note: str | None
    created_by_name: str
    created_at: datetime
    items: list[PurchaseItemOut]


class PurchaseSummary(BaseModel):
    id: uuid.UUID
    purchase_no: int
    party_id: uuid.UUID
    party_name: str
    supplier_bill_no: str | None
    purchase_date: date
    status: str
    total: Decimal
