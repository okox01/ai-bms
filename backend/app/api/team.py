from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.team import TeamMember
from app.services.team import list_members

router = APIRouter(prefix="/team", tags=["team"])


@router.get(
    "/members",
    response_model=list[TeamMember],
    responses={
        401: {"description": "Not authenticated."},
        403: {"description": "Only owners and managers can view the team."},
    },
)
def get_members(
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> list[TeamMember]:
    """List everyone in the current business. Owners and managers only."""
    return list_members(db, context.tenant.id)
