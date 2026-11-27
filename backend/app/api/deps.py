from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import InvalidTokenError, decode_access_token
from app.models import Membership, Tenant, User

# Reads the "Authorization: Bearer <token>" header. auto_error=False lets us
# return our own consistent 401 instead of FastAPI's default response.
bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentContext:
    """Who is making this request, in which business, with which role."""

    user: User
    tenant: Tenant
    role: str


# Every role that exists. Must match the check constraint on memberships.role.
VALID_ROLES = frozenset({"owner", "manager", "sales"})


def require_roles(*allowed_roles: str):
    """Build a dependency that only lets the given roles through.

    Usage:  context: CurrentContext = Depends(require_roles("owner", "manager"))
    """
    unknown = set(allowed_roles) - VALID_ROLES
    if not allowed_roles or unknown:
        # Fails when the app starts, so a typo like "manger" can never reach production.
        raise ValueError(f"Invalid roles for require_roles: {sorted(unknown) or 'none given'}")

    def check_role(context: CurrentContext = Depends(get_current_context)) -> CurrentContext:
        if context.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You don't have permission to do this.",
            )
        return context

    return check_role


def _not_authenticated() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> CurrentContext:
    """Check the token, then confirm in the database that access is still allowed."""
    if credentials is None:
        raise _not_authenticated()

    try:
        token = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _not_authenticated() from None

    # The token proves who they WERE when they logged in. The database says
    # whether they are STILL allowed: user active, business active, still a member.
    row = db.execute(
        select(User, Tenant, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(
            User.id == token.user_id,
            Tenant.id == token.tenant_id,
            User.is_active.is_(True),
            Tenant.is_active.is_(True),
        )
    ).first()
    if row is None:
        raise _not_authenticated()

    return CurrentContext(user=row.User, tenant=row.Tenant, role=row.role)
