from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.schemas.catalog import ProductCreate
from app.schemas.common import strip_text
from app.schemas.parties import PartyCreate


class ProductImportRow(ProductCreate):
    """One row of a product sheet: a normal product, plus a category NAME and opening stock."""

    category: str | None = Field(default=None, max_length=100)
    opening_stock: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)

    _strip_category = field_validator("category", mode="before")(strip_text)


class PartyImportRow(PartyCreate):
    """One row of a customer/supplier sheet."""

    @field_validator("phone", mode="before")
    @classmethod
    def restore_leading_zero(cls, value):
        # Excel turns 01712345678 into the NUMBER 1712345678, dropping the zero.
        if isinstance(value, str) and value.isdigit() and len(value) == 10 and value[0] == "1":
            return "0" + value
        return value


class RowError(BaseModel):
    row: int  # the row number as Excel shows it
    message: str


class ImportResult(BaseModel):
    created: int
    categories_created: int = 0
