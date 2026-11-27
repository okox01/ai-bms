from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Membership, Tenant, User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    SignupRequest,
    SignupResponse,
    TokenResponse,
)


class EmailAlreadyRegisteredError(Exception):
    """Raised when someone signs up with an email that already has an account."""


class InvalidCredentialsError(Exception):
    """Wrong email or password. Deliberately doesn't say which."""


class NoBusinessAccessError(Exception):
    """The login is correct, but the user has no active business to work in."""


class WrongCurrentPasswordError(Exception):
    """The 'current password' typed while changing passwords is wrong."""


class BusinessSelectionRequiredError(Exception):
    """The user belongs to several businesses and must choose one."""

    def __init__(self, businesses: list[dict]):
        super().__init__("Choose a business")
        self.businesses = businesses


# A real hash used when the email doesn't exist, so a failed login takes the same
# time whether or not the account exists (see login() below).
_DUMMY_PASSWORD_HASH = hash_password("timing-attack-protection")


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


def login(db: Session, data: LoginRequest) -> TokenResponse:
    """Check email and password, pick the business, and issue an access token."""

    # 1. Check the email and password.
    user = db.scalar(select(User).where(User.email == data.email))
    if user is None:
        verify_password(data.password, _DUMMY_PASSWORD_HASH)  # waste the same time
        raise InvalidCredentialsError
    if not verify_password(data.password, user.password_hash) or not user.is_active:
        raise InvalidCredentialsError

    # 2. Find the businesses this user can work in (only active ones).
    rows = db.execute(
        select(Membership, Tenant)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(Membership.user_id == user.id, Tenant.is_active.is_(True))
        .order_by(Tenant.name)
    ).all()

    if data.tenant_id is not None:
        rows = [row for row in rows if row.Tenant.id == data.tenant_id]
    if not rows:
        raise NoBusinessAccessError
    if len(rows) > 1:
        raise BusinessSelectionRequiredError(
            [{"tenant_id": str(tenant.id), "name": tenant.name} for _, tenant in rows]
        )

    # 3. Exactly one business: issue the token.
    membership, tenant = rows[0]
    return TokenResponse(
        access_token=create_access_token(user.id, tenant.id),
        expires_in=get_settings().access_token_expire_minutes * 60,
        tenant_id=tenant.id,
        tenant_name=tenant.name,
        role=membership.role,
    )


def change_password(db: Session, user: User, data: ChangePasswordRequest) -> None:
    """Replace the user's password, after proving they know the current one."""
    if not verify_password(data.current_password, user.password_hash):
        raise WrongCurrentPasswordError
    user.password_hash = hash_password(data.new_password)
    db.commit()
