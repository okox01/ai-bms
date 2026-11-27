from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Category(UUIDPrimaryKeyMixin, TimestampMixin, TenantScopedMixin, Base):
    """A group of products in one business, e.g. 'Soap', 'Biscuits', 'Electric wire'."""

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_categories_tenant_id_name"),
        # Lets products point at (tenant_id, id), so the database itself guarantees
        # a product and its category belong to the SAME business.
        UniqueConstraint("tenant_id", "id", name="uq_categories_tenant_id_id"),
    )

    name: Mapped[str] = mapped_column(String(100))
