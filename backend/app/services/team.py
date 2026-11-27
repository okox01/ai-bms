import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Membership, User
from app.schemas.team import TeamMember


def list_members(db: Session, tenant_id: uuid.UUID) -> list[TeamMember]:
    """Everyone who belongs to ONE business. The tenant_id filter is what keeps
    one business from ever seeing another business's people."""
    rows = db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant_id)
        .order_by(User.full_name)
    ).all()
    return [
        TeamMember(user_id=user.id, full_name=user.full_name, email=user.email, role=role)
        for user, role in rows
    ]
