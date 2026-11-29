import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.stock import MovementIn, MovementOut, StockLevel
from app.services.stock import (
    InsufficientStockError,
    ProductNotFoundError,
    UnknownUnitError,
    product_history,
    record_movement,
    stock_levels,
)

router = APIRouter(prefix="/stock", tags=["stock"])


@router.post(
    "/movements",
    response_model=MovementOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "Not enough stock for this movement."},
        422: {"description": "Invalid input, unknown product, or unknown unit."},
    },
)
def post_movement(
    data: MovementIn,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> MovementOut:
    """Record a stock change (purchase, damage, count fix...). Owners and managers only."""
    try:
        return record_movement(db, context.tenant.id, context.user, data)
    except ProductNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Product not found."
        ) from None
    except UnknownUnitError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"This product has no unit called '{exc}'.",
        ) from None
    except InsufficientStockError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Not enough stock.", "available": str(exc.available)},
        ) from None


@router.get("/levels", response_model=list[StockLevel])
def get_levels(
    low_only: bool = False,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[StockLevel]:
    """Current stock of every active product. Everyone may view it."""
    return stock_levels(db, context.tenant.id, low_only=low_only)


@router.get(
    "/products/{product_id}/movements",
    response_model=list[MovementOut],
    responses={404: {"description": "Product not found."}},
)
def get_history(
    product_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[MovementOut]:
    """A product's stock history, newest first. Owners and managers only."""
    try:
        return product_history(db, context.tenant.id, product_id, limit, offset)
    except ProductNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Product not found."
        ) from None
