import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category, Product, ProductUnit
from app.schemas.catalog import (
    CategoryIn,
    CategoryOut,
    ProductCreate,
    ProductOut,
    ProductUnitOut,
    ProductUpdate,
)


class CategoryNotFoundError(Exception):
    """No category with this id exists IN THIS BUSINESS."""


class DuplicateCategoryError(Exception):
    """This business already has a category with this name."""


class ProductNotFoundError(Exception):
    """No product with this id exists IN THIS BUSINESS."""


class DuplicateProductError(Exception):
    """This business already has a product with this name or SKU."""

    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


def _to_out(category: Category) -> CategoryOut:
    return CategoryOut(id=category.id, name=category.name)


def _get_category(db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID) -> Category:
    """Load a category only if it belongs to this business."""
    category = db.scalar(
        select(Category).where(Category.id == category_id, Category.tenant_id == tenant_id)
    )
    if category is None:
        raise CategoryNotFoundError
    return category


def _save(db: Session, category: Category) -> CategoryOut:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig.diag, "constraint_name", None) == "uq_categories_tenant_id_name":
            raise DuplicateCategoryError from exc
        raise
    return _to_out(category)


def list_categories(db: Session, tenant_id: uuid.UUID) -> list[CategoryOut]:
    categories = db.scalars(
        select(Category).where(Category.tenant_id == tenant_id).order_by(Category.name)
    )
    return [_to_out(c) for c in categories]


def create_category(db: Session, tenant_id: uuid.UUID, data: CategoryIn) -> CategoryOut:
    category = Category(tenant_id=tenant_id, name=data.name)
    db.add(category)
    return _save(db, category)


def rename_category(
    db: Session, tenant_id: uuid.UUID, category_id: uuid.UUID, data: CategoryIn
) -> CategoryOut:
    category = _get_category(db, tenant_id, category_id)
    category.name = data.name
    return _save(db, category)


# ---------------------------------------------------------------- products

_PRODUCT_UNIQUE_RULES = {
    "uq_products_tenant_id_name": "name",
    "uq_products_tenant_id_sku": "sku",
}


def _units_by_product(db: Session, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, list]:
    """Load the units of MANY products in ONE query (avoids one query per product)."""
    units: dict[uuid.UUID, list] = {product_id: [] for product_id in product_ids}
    if product_ids:
        rows = db.scalars(
            select(ProductUnit)
            .where(ProductUnit.product_id.in_(product_ids))
            .order_by(ProductUnit.factor)
        )
        for unit in rows:
            units[unit.product_id].append(ProductUnitOut(name=unit.name, factor=unit.factor))
    return units


def _product_out(product: Product, units: list, show_cost: bool) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        sku=product.sku,
        category_id=product.category_id,
        base_unit=product.base_unit,
        cost_price=product.cost_price if show_cost else None,
        sale_price=product.sale_price,
        reorder_level=product.reorder_level,
        is_active=product.is_active,
        units=units,
    )


def create_product(
    db: Session, tenant_id: uuid.UUID, data: ProductCreate, show_cost: bool
) -> ProductOut:
    if data.category_id is not None:
        _get_category(db, tenant_id, data.category_id)  # raises if not in this business

    product = Product(
        tenant_id=tenant_id,
        name=data.name,
        sku=data.sku,
        category_id=data.category_id,
        base_unit=data.base_unit,
        cost_price=data.cost_price,
        sale_price=data.sale_price,
        reorder_level=data.reorder_level,
    )
    try:
        db.add(product)
        db.flush()  # product.id is needed by its units
        for unit in data.units:
            db.add(
                ProductUnit(
                    tenant_id=tenant_id, product_id=product.id, name=unit.name, factor=unit.factor
                )
            )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        field = _PRODUCT_UNIQUE_RULES.get(getattr(exc.orig.diag, "constraint_name", None))
        if field:
            raise DuplicateProductError(field) from exc
        raise

    db.refresh(product)  # re-read what PostgreSQL actually stored (e.g. 144 -> 144.000)
    return get_product(db, tenant_id, product.id, show_cost)


def get_product(
    db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, show_cost: bool
) -> ProductOut:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        raise ProductNotFoundError
    units = _units_by_product(db, [product.id])[product.id]
    return _product_out(product, units, show_cost)


def _escape_like(text: str) -> str:
    """Make %, _ and backslashes in the search text match themselves, not act as wildcards."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_products(
    db: Session,
    tenant_id: uuid.UUID,
    show_cost: bool,
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[ProductOut]:
    query = select(Product).where(Product.tenant_id == tenant_id)
    if not include_inactive:
        query = query.where(Product.is_active.is_(True))
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if search:
        pattern = f"%{_escape_like(search.strip())}%"
        query = query.where(
            or_(
                Product.name.ilike(pattern, escape="\\"),
                Product.sku.ilike(pattern, escape="\\"),
            )
        )
    # Sort by name, then id, so pages never overlap or skip when names are equal.
    query = query.order_by(Product.name, Product.id).limit(limit).offset(offset)

    products = list(db.scalars(query))
    units = _units_by_product(db, [p.id for p in products])
    return [_product_out(p, units[p.id], show_cost) for p in products]


def update_product(
    db: Session,
    tenant_id: uuid.UUID,
    product_id: uuid.UUID,
    data: ProductUpdate,
    show_cost: bool,
) -> ProductOut:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if product is None:
        raise ProductNotFoundError

    changes = data.model_dump(exclude_unset=True)  # only the fields the client sent
    if changes.get("category_id") is not None:
        _get_category(db, tenant_id, changes["category_id"])
    for field, value in changes.items():
        setattr(product, field, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        field = _PRODUCT_UNIQUE_RULES.get(getattr(exc.orig.diag, "constraint_name", None))
        if field:
            raise DuplicateProductError(field) from exc
        raise

    db.refresh(product)
    return get_product(db, tenant_id, product.id, show_cost)
