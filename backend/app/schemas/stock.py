import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Sales and sale returns are NOT recorded here: they will come from invoices, so that
# stock and money always change together. This endpoint is for everything else.
ManualMovementType = Literal["opening", "purchase", "purchase_return", "damage", "adjustment"]


class MovementIn(BaseModel):
    """A stock change entered by a person, in any unit of the product."""

    product_id: uuid.UUID
    movement_type: ManualMovementType
    # Always the amount moved. Only an adjustment may be negative (to reduce stock).
    quantity: Decimal = Field(max_digits=14, decimal_places=3)
    # A unit name like "carton". Empty means the product's base unit.
    unit: str | None = Field(default=None, max_length=30)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    note: str | None = Field(default=None, max_length=255)

    @field_validator("unit", "note", mode="before")
    @classmethod
    def blank_means_none(cls, value):
        if isinstance(value, str):
            value = value.strip()
        return value or None

    @model_validator(mode="after")
    def quantity_must_make_sense(self) -> "MovementIn":
        if self.quantity == 0:
            raise ValueError("Quantity cannot be zero.")
        if self.movement_type != "adjustment" and self.quantity < 0:
            raise ValueError("Quantity must be positive; only adjustments may be negative.")
        return self


class MovementOut(BaseModel):
    """One ledger row. quantity is signed and in the product's base unit."""

    id: uuid.UUID
    product_id: uuid.UUID
    movement_type: str
    quantity: Decimal
    unit_cost: Decimal | None
    note: str | None
    created_by: uuid.UUID
    created_by_name: str
    created_at: datetime


class StockLevel(BaseModel):
    """How much of one product is in stock right now."""

    product_id: uuid.UUID
    name: str
    base_unit: str
    quantity: Decimal
    reorder_level: Decimal | None
    is_low: bool
