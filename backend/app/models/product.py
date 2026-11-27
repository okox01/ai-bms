import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Product(UUIDPrimaryKeyMixin, TimestampMixin, TenantScopedMixin, Base):
    """Something a business buys and sells. Prices are per BASE unit (e.g. per piece)."""

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_products_tenant_id_name"),
        UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_id_sku"),
        # Lets product_units point at (tenant_id, id): same-business guarantee.
        UniqueConstraint("tenant_id", "id", name="uq_products_tenant_id_id"),
        # The category must belong to the same business as the product.
        ForeignKeyConstraint(
            ["tenant_id", "category_id"],
            ["categories.tenant_id", "categories.id"],
            name="fk_products_tenant_id_category_id_categories",
        ),
        CheckConstraint("cost_price >= 0", name="cost_price_non_negative"),
        CheckConstraint("sale_price >= 0", name="sale_price_non_negative"),
        CheckConstraint("reorder_level >= 0", name="reorder_level_non_negative"),
    )

    name: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str | None] = mapped_column(String(64))
    category_id: Mapped[uuid.UUID | None]
    base_unit: Mapped[str] = mapped_column(String(30), server_default="piece")
    cost_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    sale_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
