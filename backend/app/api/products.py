import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.catalog import ProductCreate, ProductOut
from app.services.catalog import (
    CategoryNotFoundError,
    DuplicateProductError,
    ProductNotFoundError,
    create_product,
    get_product,
    list_products,
)

router = APIRouter(prefix="/products", tags=["products"])


def can_see_cost(context: CurrentContext) -> bool:
    """Cost price reveals profit margins: only owners and managers may see it."""
    return context.role in ("owner", "manager")


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "A product with this name or SKU already exists."},
        422: {"description": "Invalid input, or the category doesn't exist."},
    },
)
def post_product(
    data: ProductCreate,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Create a product, optionally with larger units. Owners and managers only."""
    try:
        return create_product(db, context.tenant.id, data, show_cost=True)
    except CategoryNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Category not found."
        ) from None
    except DuplicateProductError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A product with this {exc.field} already exists.",
        ) from None


@router.get("", response_model=list[ProductOut])
def get_products(
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    """All active products of the current business, sorted by name."""
    return list_products(db, context.tenant.id, show_cost=can_see_cost(context))


@router.get(
    "/{product_id}",
    response_model=ProductOut,
    responses={404: {"description": "Product not found."}},
)
def get_one_product(
    product_id: uuid.UUID,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> ProductOut:
    """One product of the current business."""
    try:
        return get_product(db, context.tenant.id, product_id, show_cost=can_see_cost(context))
    except ProductNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found."
        ) from None
