from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.expenses import ExpenseCategory, ExpenseIn, ExpenseOut, ExpenseSummary
from app.services.expenses import (
    FutureDateError,
    InvalidRangeError,
    list_expenses,
    record_expense,
    summarize_expenses,
)

router = APIRouter(prefix="/expenses", tags=["expenses"])


@router.post(
    "",
    response_model=ExpenseOut,
    status_code=status.HTTP_201_CREATED,
    responses={422: {"description": "Invalid input or future date."}},
)
def post_expense(
    data: ExpenseIn,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> ExpenseOut:
    """Record money spent running the business. Owners and managers only."""
    try:
        return record_expense(db, context.tenant.id, context.user, data)
    except FutureDateError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="An expense cannot be dated in the future.",
        ) from None


@router.get("", response_model=list[ExpenseOut])
def get_expenses(
    category: ExpenseCategory | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[ExpenseOut]:
    """Expenses of the current business, newest first."""
    return list_expenses(
        db,
        context.tenant.id,
        category=category,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", response_model=ExpenseSummary)
def get_expense_summary(
    date_from: date | None = None,
    date_to: date | None = None,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> ExpenseSummary:
    """Total spent per category. Without dates: this month so far."""
    try:
        return summarize_expenses(db, context.tenant.id, date_from, date_to)
    except InvalidRangeError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must not be after date_to.",
        ) from None
