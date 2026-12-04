import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.payments import PayableOut, PaymentOut, SupplierPaymentIn
from app.services.ledger import FutureDateError
from app.services.payables import (
    SupplierNotFoundError,
    pay_supplier,
    payable_of,
    payables,
)

router = APIRouter(tags=["supplier payables"])


@router.post(
    "/supplier-payments",
    response_model=PaymentOut,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Invalid input, unknown supplier, or future date."}},
)
def post_supplier_payment(
    data: SupplierPaymentIn,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PaymentOut:
    """Record money paid to a supplier. Owners and managers only."""
    try:
        return pay_supplier(db, context.tenant.id, context.user, data)
    except SupplierNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Supplier not found."
        ) from None
    except FutureDateError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A payment cannot be dated in the future.",
        ) from None


@router.get(
    "/parties/{party_id}/payable",
    response_model=PayableOut,
    responses={404: {"description": "Supplier not found."}},
)
def get_payable(
    party_id: uuid.UUID,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PayableOut:
    """What the business owes one supplier."""
    try:
        return payable_of(db, context.tenant.id, party_id)
    except SupplierNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found."
        ) from None


@router.get("/payables", response_model=list[PayableOut])
def get_payables(
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[PayableOut]:
    """Every supplier the business owes money to, biggest amount first."""
    return payables(db, context.tenant.id)
