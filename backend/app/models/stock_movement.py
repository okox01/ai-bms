import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, UUIDPrimaryKeyMixin

# Which way each kind of movement moves stock. Kept in one place so the database
# rule below and the Python code always agree.
STOCK_IN = ("opening", "purchase", "sale_return")
STOCK_OUT = ("sale", "purchase_return", "damage")
EITHER = ("adjustment",)
MOVEMENT_TYPES = STOCK_IN + STOCK_OUT + EITHER


def _sql_list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


class StockMovement(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """One change to a product's stock, in BASE units. Never updated or deleted.

    quantity is signed: positive adds stock, negative removes it.
    Current stock of a product = SUM(quantity) of its movements.
    """

    __tablename__ = "stock_movements"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_stock_movements_tenant_id_product_id_products",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
        CheckConstraint(
            f"movement_type IN ({_sql_list(MOVEMENT_TYPES)})", name="movement_type_valid"
        ),
        # The sign must match the kind of movement: a sale can never ADD stock.
        CheckConstraint(
            f"(movement_type IN ({_sql_list(STOCK_IN)}) AND quantity > 0)"
            f" OR (movement_type IN ({_sql_list(STOCK_OUT)}) AND quantity < 0)"
            f" OR movement_type IN ({_sql_list(EITHER)})",
            name="quantity_sign_matches_type",
        ),
        CheckConstraint("unit_cost >= 0", name="unit_cost_non_negative"),
        # Movements made by an invoice point back at it (empty for manual movements).
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            name="fk_stock_movements_tenant_id_invoice_id_invoices",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "purchase_id"],
            ["purchases.tenant_id", "purchases.id"],
            name="fk_stock_movements_tenant_id_purchase_id_purchases",
            ondelete="RESTRICT",
        ),
        # Fast "history of one product" and "stock of one product" queries.
        Index(
            "ix_stock_movements_tenant_id_product_id_created_at",
            "tenant_id",
            "product_id",
            "created_at",
        ),
    )

    product_id: Mapped[uuid.UUID]
    movement_type: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    note: Mapped[str | None] = mapped_column(String(255))
    invoice_id: Mapped[uuid.UUID | None]
    purchase_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
