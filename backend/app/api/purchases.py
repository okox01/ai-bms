import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.purchases import PurchaseCreate, PurchaseOut, PurchaseSummary
from app.services.purchases import (
    DiscountTooLargeError,
    PaidTooMuchError,
    ProductUnavailableError,
    PurchaseNotFoundError,
    SupplierNotFoundError,
    create_purchase,
    get_purchase,
    list_purchases,
)
from app.services.stock import UnknownUnitError

router = APIRouter(prefix="/purchases", tags=["purchases"])


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


@router.post(
    "",
    response_model=PurchaseOut,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Invalid input, unknown supplier, product or unit."}},
)
def post_purchase(
    data: PurchaseCreate,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PurchaseOut:
    """Enter a supplier's bill: adds stock and updates cost prices. Owners and managers only."""
    try:
        return create_purchase(db, context.tenant.id, context.user, data)
    except SupplierNotFoundError:
        raise _unprocessable("Supplier not found.") from None
    except ProductUnavailableError:
        raise _unprocessable("A product was not found or is inactive.") from None
    except UnknownUnitError as exc:
        raise _unprocessable(f"No unit called '{exc}' for this product.") from None
    except DiscountTooLargeError:
        raise _unprocessable("The discount cannot be larger than the subtotal.") from None
    except PaidTooMuchError:
        raise _unprocessable("The amount paid cannot be more than the bill total.") from None


@router.get("", response_model=list[PurchaseSummary])
def get_purchases(
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[PurchaseSummary]:
    """Purchases of the current business, newest first. Owners and managers only."""
    return list_purchases(
        db,
        context.tenant.id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{purchase_id}", response_model=PurchaseOut, responses={404: {"description": "Not found."}}
)
def get_one_purchase(
    purchase_id: uuid.UUID,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PurchaseOut:
    try:
        return get_purchase(db, context.tenant.id, purchase_id)
    except PurchaseNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Purchase not found."
        ) from None
