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


class Invoice(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """A sale to a customer. Never deleted: a mistake is fixed by cancelling it."""

    __tablename__ = "invoices"
    __table_args__ = (
        # Invoice numbers run 1, 2, 3... separately for each business.
        UniqueConstraint("tenant_id", "invoice_no", name="uq_invoices_tenant_id_invoice_no"),
        UniqueConstraint("tenant_id", "id", name="uq_invoices_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_invoices_tenant_id_party_id_parties",
            ondelete="RESTRICT",
        ),
        CheckConstraint("status IN ('posted', 'cancelled')", name="status_valid"),
        CheckConstraint("subtotal >= 0 AND discount >= 0", name="amounts_non_negative"),
        CheckConstraint("discount <= subtotal", name="discount_not_above_subtotal"),
        # The total can never disagree with its parts.
        CheckConstraint("total = subtotal - discount", name="total_matches_parts"),
        # A cancelled invoice always records WHEN it was cancelled, and a posted one never does.
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)",
            name="cancelled_at_matches_status",
        ),
        Index("ix_invoices_tenant_id_party_id", "tenant_id", "party_id"),
        Index("ix_invoices_tenant_id_invoice_date", "tenant_id", "invoice_date"),
    )

    invoice_no: Mapped[int] = mapped_column(Integer)
    party_id: Mapped[uuid.UUID]
    invoice_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), server_default="posted")
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    cancel_reason: Mapped[str | None] = mapped_column(String(255))


class InvoiceItem(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """One line of an invoice. Prices and costs are copied here at the moment of sale."""

    __tablename__ = "invoice_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            name="fk_invoice_items_tenant_id_invoice_id_invoices",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_invoice_items_tenant_id_product_id_products",
            ondelete="RESTRICT",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_quantity > 0", name="unit_quantity_positive"),
        CheckConstraint("unit_price >= 0 AND unit_cost >= 0", name="prices_non_negative"),
        CheckConstraint("line_total >= 0", name="line_total_non_negative"),
        Index("ix_invoice_items_invoice_id", "invoice_id"),
    )

    invoice_id: Mapped[uuid.UUID]
    product_id: Mapped[uuid.UUID]
    # What the salesperson entered, for printing: "2 carton".
    unit_name: Mapped[str] = mapped_column(String(30))
    unit_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    # The same amount in base units, used for stock: 288 (pieces).
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    # Per BASE unit, frozen at the moment of sale.
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
