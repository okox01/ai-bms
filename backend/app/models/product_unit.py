import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ProductUnit(UUIDPrimaryKeyMixin, TimestampMixin, TenantScopedMixin, Base):
    """A larger unit a product is bought or sold in, e.g. 'carton' = 144 pieces.

    `factor` is how many BASE units one of this unit contains.
    """

    __tablename__ = "product_units"
    __table_args__ = (
        UniqueConstraint("product_id", "name", name="uq_product_units_product_id_name"),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_product_units_tenant_id_product_id_products",
            ondelete="CASCADE",
        ),
        CheckConstraint("factor > 0", name="factor_positive"),
    )

    product_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(30))
    factor: Mapped[Decimal] = mapped_column(Numeric(14, 3))
