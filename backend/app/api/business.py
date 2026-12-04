from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.business import BusinessOut, BusinessUpdate
from app.services.business import business_out, update_business

router = APIRouter(prefix="/business", tags=["business"])


@router.get("", response_model=BusinessOut)
def get_business(context: CurrentContext = Depends(get_current_context)) -> BusinessOut:
    """The current business's profile, as printed on invoices."""
    return business_out(context.tenant)


@router.patch("", response_model=BusinessOut)
def patch_business(
    data: BusinessUpdate,
    context: CurrentContext = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> BusinessOut:
    """Change the business name, phone or address. Owner only."""
    return update_business(db, context.tenant, data)
