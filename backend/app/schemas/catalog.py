import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CategoryIn(BaseModel):
    """What the client sends to create or rename a category."""

    name: str = Field(min_length=1, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class CategoryOut(BaseModel):
    """A category as the API returns it."""

    id: uuid.UUID
    name: str


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class ProductUnitIn(BaseModel):
    """A larger unit, e.g. {"name": "carton", "factor": 144} = 144 base units."""

    name: str = Field(min_length=1, max_length=30)
    factor: Decimal = Field(gt=0, max_digits=14, decimal_places=3)

    _strip_name = field_validator("name", mode="before")(_strip)


class ProductCreate(BaseModel):
    """What the client sends to create a product. Prices are per base unit."""

    name: str = Field(min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=64)
    category_id: uuid.UUID | None = None
    base_unit: str = Field(default="piece", min_length=1, max_length=30)
    cost_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    sale_price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    units: list[ProductUnitIn] = Field(default_factory=list, max_length=10)

    _strip_text = field_validator("name", "sku", "base_unit", mode="before")(_strip)

    @field_validator("sku")
    @classmethod
    def empty_sku_means_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def unit_names_are_unique(self) -> "ProductCreate":
        names = [u.name.lower() for u in self.units]
        if len(names) != len(set(names)):
            raise ValueError("Each unit name may appear only once.")
        if self.base_unit.lower() in names:
            raise ValueError("A unit cannot have the same name as the base unit.")
        return self


class ProductUnitOut(BaseModel):
    name: str
    factor: Decimal


class ProductOut(BaseModel):
    """A product as the API returns it. cost_price is null for salespeople."""

    id: uuid.UUID
    name: str
    sku: str | None
    category_id: uuid.UUID | None
    base_unit: str
    cost_price: Decimal | None
    sale_price: Decimal
    reorder_level: Decimal | None
    is_active: bool
    units: list[ProductUnitOut]


class ProductUpdate(BaseModel):
    """Fields an owner or manager may change. Only the fields SENT are changed.

    base_unit and units are deliberately absent: changing what "1" means after stock
    has been counted would silently corrupt every quantity. Unknown fields are rejected.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    sku: str | None = Field(default=None, max_length=64)
    category_id: uuid.UUID | None = None
    cost_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    sale_price: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    reorder_level: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=3)
    is_active: bool | None = None

    _strip_text = field_validator("name", "sku", mode="before")(_strip)

    @field_validator("sku")
    @classmethod
    def empty_sku_means_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def required_fields_cannot_be_cleared(self) -> "ProductUpdate":
        for field in ("name", "cost_price", "sale_price", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self
