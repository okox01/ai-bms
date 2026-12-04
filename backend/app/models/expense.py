import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, UUIDPrimaryKeyMixin

EXPENSE_CATEGORIES = (
    "rent",
    "salary",
    "transport",
    "utilities",
    "mobile_internet",
    "maintenance",
    "entertainment",
    "other",
)


class Expense(UUIDPrimaryKeyMixin, TenantScopedMixin, Base):
    """Money spent running the business (not on stock). Never edited or deleted."""

    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "category IN ('rent', 'salary', 'transport', 'utilities', 'mobile_internet', "
            "'maintenance', 'entertainment', 'other')",
            name="category_valid",
        ),
        CheckConstraint(
            "method IN ('cash', 'bkash', 'nagad', 'rocket', 'bank', 'other')", name="method_valid"
        ),
        Index("ix_expenses_tenant_id_expense_date", "tenant_id", "expense_date"),
    )

    category: Mapped[str] = mapped_column(String(20))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    method: Mapped[str] = mapped_column(String(10))
    expense_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
