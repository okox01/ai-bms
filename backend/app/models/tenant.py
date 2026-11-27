from sqlalchemy import Boolean, String, text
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
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
