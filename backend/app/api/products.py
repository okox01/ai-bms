import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.catalog import ProductCreate, ProductOut, ProductUpdate
from app.services.catalog import (
    CategoryNotFoundError,
    DuplicateProductError,
    ProductNotFoundError,
    create_product,
    get_product,
    list_products,
    update_product,
)

router = APIRouter(prefix="/products", tags=["products"])

CATEGORY_NOT_FOUND = HTTPException(
    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Category not found."
)
PRODUCT_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Product not found."
)


def duplicate(exc: DuplicateProductError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=f"A product with this {exc.field} already exists.",
    )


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
        raise CATEGORY_NOT_FOUND from None
    except DuplicateProductError as exc:
        raise duplicate(exc) from None


@router.get("", response_model=list[ProductOut])
def get_products(
    q: str | None = Query(default=None, max_length=100, description="Search name or SKU"),
    category_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ProductOut]:
    """Products of the current business, sorted by name, one page at a time."""
    return list_products(
        db,
        context.tenant.id,
        show_cost=can_see_cost(context),
        search=q,
        category_id=category_id,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )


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
        raise PRODUCT_NOT_FOUND from None


@router.patch(
    "/{product_id}",
    response_model=ProductOut,
    responses={
        404: {"description": "Product not found."},
        409: {"description": "A product with this name or SKU already exists."},
        422: {"description": "Invalid input, or the category doesn't exist."},
    },
)
def patch_product(
    product_id: uuid.UUID,
    data: ProductUpdate,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Change some fields of a product. Only the fields sent are changed."""
    try:
        return update_product(db, context.tenant.id, product_id, data, show_cost=True)
    except ProductNotFoundError:
        raise PRODUCT_NOT_FOUND from None
    except CategoryNotFoundError:
        raise CATEGORY_NOT_FOUND from None
    except DuplicateProductError as exc:
        raise duplicate(exc) from None
