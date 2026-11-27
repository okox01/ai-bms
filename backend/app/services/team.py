import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Membership, User
from app.schemas.team import AddMemberRequest, TeamMember


class AlreadyMemberError(Exception):
    """This person already belongs to this business."""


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


def add_member(db: Session, tenant_id: uuid.UUID, data: AddMemberRequest) -> TeamMember:
    """Add a person to ONE business. Creates their account if they don't have one."""
    user = db.scalar(select(User).where(User.email == data.email))

    if user is None:
        user = User(
            email=data.email,
            password_hash=hash_password(data.temporary_password),
            full_name=data.full_name,
            phone=data.phone,
        )
        db.add(user)
    elif db.scalar(
        select(Membership.id).where(
            Membership.user_id == user.id, Membership.tenant_id == tenant_id
        )
    ):
        raise AlreadyMemberError(data.email)
    # If the account already exists, we never touch its password or name:
    # one business owner must not be able to take over someone else's login.

    try:
        db.flush()  # makes sure user.id exists for a brand-new account
        db.add(Membership(user_id=user.id, tenant_id=tenant_id, role=data.role))
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # Two owners' requests arriving at the same moment: the database rule wins.
        if getattr(exc.orig.diag, "constraint_name", None) == "uq_memberships_user_id_tenant_id":
            raise AlreadyMemberError(data.email) from exc
        raise

    return TeamMember(user_id=user.id, full_name=user.full_name, email=user.email, role=data.role)
