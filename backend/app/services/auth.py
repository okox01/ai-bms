from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Membership, Tenant, User
from app.schemas.auth import SignupRequest, SignupResponse


class EmailAlreadyRegisteredError(Exception):
    """Raised when someone signs up with an email that already has an account."""


def signup_business(db: Session, data: SignupRequest) -> SignupResponse:
    """Create a business, its owner's account, and the owner membership, all or nothing."""

    # 1. Friendly early check: is this email already taken?
    if db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise EmailAlreadyRegisteredError(data.email)

    # 2. Build the three rows.
    tenant = Tenant(name=data.business_name)
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        phone=data.phone,
    )

    try:
        db.add_all([tenant, user])
        db.flush()  # send the INSERTs now, so tenant.id and user.id exist

        membership = Membership(user_id=user.id, tenant_id=tenant.id, role="owner")
        db.add(membership)
        db.commit()  # save all three rows together
    except IntegrityError as exc:
        db.rollback()  # undo everything from this signup
        # Two signups with the same email at the same moment: the database's
        # unique rule stops the second one, even if both passed step 1.
        if getattr(exc.orig.diag, "constraint_name", None) == "uq_users_email":
            raise EmailAlreadyRegisteredError(data.email) from exc
        raise

    return SignupResponse(
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        user_id=user.id,
        email=user.email,
        role=membership.role,
    )