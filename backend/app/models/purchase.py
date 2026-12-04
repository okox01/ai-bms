import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, UUIDPrimaryKeyMixin


class Purchase(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """Goods bought from a supplier. The mirror image of an invoice."""

    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "purchase_no", name="uq_purchases_tenant_id_purchase_no"),
        UniqueConstraint("tenant_id", "id", name="uq_purchases_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_purchases_tenant_id_party_id_parties",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('posted', 'cancelled')", name="status_valid"),
        CheckConstraint("subtotal >= 0 AND discount >= 0", name="amounts_non_negative"),
        CheckConstraint("discount <= subtotal", name="discount_not_above_subtotal"),
        CheckConstraint("total = subtotal - discount", name="total_matches_parts"),
        Index("ix_purchases_tenant_id_party_id", "tenant_id", "party_id"),
        Index("ix_purchases_tenant_id_purchase_date", "tenant_id", "purchase_date"),
    )

    # Our own running number: 1, 2, 3... per business.
    purchase_no: Mapped[int] = mapped_column(Integer)
    party_id: Mapped[uuid.UUID]
    # The number printed on the SUPPLIER's bill, to match their paperwork.
    supplier_bill_no: Mapped[str | None] = mapped_column(String(50))
    purchase_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), server_default="posted")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PurchaseItem(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """One line of a purchase bill, exactly as the supplier priced it."""

    __tablename__ = "purchase_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "purchase_id"],
            ["purchases.tenant_id", "purchases.id"],
            name="fk_purchase_items_tenant_id_purchase_id_purchases",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_purchase_items_tenant_id_product_id_products",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity > 0 AND unit_quantity > 0", name="quantities_positive"),
        CheckConstraint("price_per_unit >= 0 AND line_total >= 0", name="amounts_non_negative"),
        Index("ix_purchase_items_purchase_id", "purchase_id"),
    )

    purchase_id: Mapped[uuid.UUID]
    product_id: Mapped[uuid.UUID]
    # As written on the bill: "2 carton at 5,400 each".
    unit_name: Mapped[str] = mapped_column(String(30))
    unit_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    price_per_unit: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    # The same amount in base units, for stock: 288 (pieces).
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
