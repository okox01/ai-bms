import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.catalog import CategoryIn, CategoryOut
from app.services.catalog import (
    CategoryNotFoundError,
    DuplicateCategoryError,
    create_category,
    list_categories,
    rename_category,
)

router = APIRouter(prefix="/categories", tags=["categories"])

DUPLICATE = HTTPException(
    status_code=status.HTTP_409_CONFLICT,
    detail="A category with this name already exists.",
)
NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")


@router.get("", response_model=list[CategoryOut])
def get_categories(
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[CategoryOut]:
    """All categories of the current business. Any role may view them."""
    return list_categories(db, context.tenant.id)


@router.post(
    "",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "A category with this name already exists."}},
)
def post_category(
    data: CategoryIn,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> CategoryOut:
    """Create a category. Owners and managers only."""
    try:
        return create_category(db, context.tenant.id, data)
    except DuplicateCategoryError:
        raise DUPLICATE from None


@router.patch(
    "/{category_id}",
    response_model=CategoryOut,
    responses={
        404: {"description": "Category not found."},
        409: {"description": "A category with this name already exists."},
    },
)
def patch_category(
    category_id: uuid.UUID,
    data: CategoryIn,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> CategoryOut:
    """Rename a category. Owners and managers only."""
    try:
        return rename_category(db, context.tenant.id, category_id, data)
    except CategoryNotFoundError:
        raise NOT_FOUND from None
    except DuplicateCategoryError:
        raise DUPLICATE from None
