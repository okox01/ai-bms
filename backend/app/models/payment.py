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
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, UUIDPrimaryKeyMixin

PAYMENT_METHODS = ("cash", "bkash", "nagad", "rocket", "bank", "other")


class Payment(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """Money received from a customer ("in") or paid to a supplier ("out").

    Never updated or deleted, like the stock ledger. A customer's baki is
    SUM(their posted invoices) - SUM(their "in" payments).
    """

    __tablename__ = "payments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "party_id"],
            ["parties.tenant_id", "parties.id"],
            name="fk_payments_tenant_id_party_id_parties",
            ondelete="RESTRICT",
        ),
        # Optional: set when the payment was taken together with an invoice.
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            name="fk_payments_tenant_id_invoice_id_invoices",
            ondelete="RESTRICT",
        ),
        # Optional: set when a supplier was paid together with a purchase.
        ForeignKeyConstraint(
            ["tenant_id", "purchase_id"],
            ["purchases.tenant_id", "purchases.id"],
            name="fk_payments_tenant_id_purchase_id_purchases",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_payments_tenant_id_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("direction IN ('in', 'out')", name="direction_valid"),
        CheckConstraint(
            "method IN ('cash', 'bkash', 'nagad', 'rocket', 'bank', 'other')", name="method_valid"
        ),
        Index("ix_payments_tenant_id_party_id", "tenant_id", "party_id"),
        Index("ix_payments_tenant_id_payment_date", "tenant_id", "payment_date"),
    )

    party_id: Mapped[uuid.UUID]
    direction: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    payment_date: Mapped[date] = mapped_column(Date)
    # e.g. a bKash transaction ID or a cheque number, to match against statements.
    reference: Mapped[str | None] = mapped_column(String(100))
    note: Mapped[str | None] = mapped_column(String(255))
    invoice_id: Mapped[uuid.UUID | None]
    purchase_id: Mapped[uuid.UUID | None]
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
