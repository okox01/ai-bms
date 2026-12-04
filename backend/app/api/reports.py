from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.reports import ProfitReport
from app.services.reports import InvalidRangeError, profit_report

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get(
    "/profit",
    response_model=ProfitReport,
    responses={422: {"description": "date_from is after date_to."}},
)
def get_profit_report(
    date_from: date | None = None,
    date_to: date | None = None,
    top: int = Query(default=5, ge=1, le=50),
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> ProfitReport:
    """Sales, cost, expenses and profit for a period. Without dates: this month so far.

    For today's sales, pass the same date as date_from and date_to.
    """
    try:
        return profit_report(db, context.tenant.id, date_from, date_to, top)
    except InvalidRangeError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must not be after date_to.",
        ) from None
