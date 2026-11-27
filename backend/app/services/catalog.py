import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category
from app.schemas.catalog import CategoryIn, CategoryOut


class CategoryNotFoundError(Exception):
    """No category with this id exists IN THIS BUSINESS."""


class DuplicateCategoryError(Exception):
    """This business already has a category with this name."""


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
