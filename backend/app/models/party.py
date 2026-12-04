from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin

PARTY_TYPES = ("customer", "supplier", "both")


class Party(UUIDPrimaryKeyMixin, TimestampMixin, TenantScopedMixin, Base):
    """Someone a business trades with: a customer (retailer), a supplier, or both."""

    __tablename__ = "parties"
    __table_args__ = (
        CheckConstraint("party_type IN ('customer', 'supplier', 'both')", name="party_type_valid"),
        CheckConstraint("credit_limit >= 0", name="credit_limit_non_negative"),
        CheckConstraint("opening_receivable >= 0", name="opening_receivable_non_negative"),
        CheckConstraint("opening_payable >= 0", name="opening_payable_non_negative"),
        # One phone number = one party per business, so the same shop isn't entered twice.
        UniqueConstraint("tenant_id", "phone", name="uq_parties_tenant_id_phone"),
        # Added now, before anything needs it: invoices and payments will point at
        # (tenant_id, id) to guarantee a party belongs to the same business.
        UniqueConstraint("tenant_id", "id", name="uq_parties_tenant_id_id"),
        Index("ix_parties_tenant_id_name", "tenant_id", "name"),
    )

    name: Mapped[str] = mapped_column(String(200))
    party_type: Mapped[str] = mapped_column(String(10), server_default="customer")
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(300))
    # Maximum baki allowed. Empty means no limit has been set.
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # Money owed from BEFORE this business started using the app (the old khata).
    # Receivable: the customer owes us. Payable: we owe the supplier.
    # Stored here, not as an invoice, so old dues never count as this month's sales.
    opening_receivable: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    opening_payable: Mapped[Decimal] = mapped_column(Numeric(14, 2), server_default="0")
    opening_date: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
