import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.payments import BalanceOut, DueOut, PaymentIn, PaymentOut, StatementLine
from app.services.ledger import (
    CustomerNotFoundError,
    FutureDateError,
    balance_of,
    dues,
    list_payments,
    record_payment,
    statement,
)

router = APIRouter(tags=["payments & dues"])

CUSTOMER_NOT_FOUND = HTTPException(
    status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found."
)


@router.post(
    "/payments",
    response_model=PaymentOut,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Invalid input, unknown customer, or future date."}},
)
def post_payment(
    data: PaymentIn,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> PaymentOut:
    """Record money received from a customer. Every role may collect payments."""
    try:
        return record_payment(db, context.tenant.id, context.user, data)
    except CustomerNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Customer not found."
        ) from None
    except FutureDateError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A payment cannot be dated in the future.",
        ) from None


@router.get("/payments", response_model=list[PaymentOut])
def get_payments(
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[PaymentOut]:
    """Payments received, newest first. Owners and managers only."""
    return list_payments(
        db,
        context.tenant.id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/parties/{party_id}/balance",
    response_model=BalanceOut,
    responses={404: {"description": "Customer not found."}},
)
def get_balance(
    party_id: uuid.UUID,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> BalanceOut:
    """A customer's baki, credit left and aging. Everyone may see it before selling."""
    try:
        return balance_of(db, context.tenant.id, party_id)
    except CustomerNotFoundError:
        raise CUSTOMER_NOT_FOUND from None


@router.get(
    "/parties/{party_id}/statement",
    response_model=list[StatementLine],
    responses={404: {"description": "Customer not found."}},
)
def get_statement(
    party_id: uuid.UUID,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[StatementLine]:
    """The customer's khata: every invoice and payment with a running balance."""
    try:
        return statement(db, context.tenant.id, party_id)
    except CustomerNotFoundError:
        raise CUSTOMER_NOT_FOUND from None


@router.get("/dues", response_model=list[DueOut])
def get_dues(
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[DueOut]:
    """Every customer who owes money, biggest baki first. Owners and managers only."""
    return dues(db, context.tenant.id)
