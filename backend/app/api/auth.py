from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context
from app.core.database import get_db
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    MeResponse,
    SignupRequest,
    SignupResponse,
    TokenResponse,
)
from app.services.auth import (
    BusinessSelectionRequiredError,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    NoBusinessAccessError,
    WrongCurrentPasswordError,
    change_password,
    login,
    signup_business,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/signup",
    response_model=SignupResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "An account with this email already exists."}},
)
def signup(data: SignupRequest, db: Session = Depends(get_db)) -> SignupResponse:
    """Register a new business and its owner account."""
    try:
        return signup_business(db, data)
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        401: {"description": "Incorrect email or password."},
        403: {"description": "No access to an active business."},
        409: {"description": "The user belongs to several businesses and must choose one."},
    },
)
def login_endpoint(data: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Log in and receive an access token for one business."""
    try:
        return login(db, data)
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except NoBusinessAccessError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have access to an active business.",
        ) from None
    except BusinessSelectionRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Choose a business to log in to.", "businesses": exc.businesses},
        ) from None


@router.get(
    "/me", response_model=MeResponse, responses={401: {"description": "Not authenticated."}}
)
def me(context: CurrentContext = Depends(get_current_context)) -> MeResponse:
    """Who am I? Returns the logged-in user and their current business."""
    return MeResponse(
        user_id=context.user.id,
        email=context.user.email,
        full_name=context.user.full_name,
        tenant_id=context.tenant.id,
        tenant_name=context.tenant.name,
        role=context.role,
    )


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        400: {"description": "The current password is incorrect."},
        401: {"description": "Not authenticated."},
    },
)
def change_password_endpoint(
    data: ChangePasswordRequest,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> None:
    """Change your own password. Requires your current password."""
    try:
        change_password(db, context.user, data)
    except WrongCurrentPasswordError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The current password is incorrect.",
        ) from None
