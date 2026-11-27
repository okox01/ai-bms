from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.team import AddMemberRequest, TeamMember
from app.services.team import AlreadyMemberError, add_member, list_members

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


@router.post(
    "/members",
    response_model=TeamMember,
    status_code=status.HTTP_201_CREATED,
    responses={
        401: {"description": "Not authenticated."},
        403: {"description": "Only owners can add team members."},
        409: {"description": "This person is already in the business."},
    },
)
def create_member(
    data: AddMemberRequest,
    context: CurrentContext = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> TeamMember:
    """Add a manager or salesperson to the current business. Owners only."""
    try:
        return add_member(db, context.tenant.id, data)
    except AlreadyMemberError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This person is already a member of this business.",
        ) from None
