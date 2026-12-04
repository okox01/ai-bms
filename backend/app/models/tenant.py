from sqlalchemy import Boolean, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class Tenant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One business using the platform. Every business table will reference this."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200))
    business_type: Mapped[str] = mapped_column(String(50), server_default="wholesale")
    locale: Mapped[str] = mapped_column(String(5), server_default="bn")
    currency: Mapped[str] = mapped_column(String(3), server_default="BDT")
    # Printed at the top of every invoice, so customers know who to call.
    phone: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # The number the next invoice of this business will get (1, 2, 3...).
    next_invoice_no: Mapped[int] = mapped_column(Integer, server_default="1")
    next_purchase_no: Mapped[int] = mapped_column(Integer, server_default="1")
