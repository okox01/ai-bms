from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.auth import LoginRequest, SignupRequest, SignupResponse, TokenResponse
from app.services.auth import (
    BusinessSelectionRequiredError,
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    NoBusinessAccessError,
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
        )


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
        )
    except NoBusinessAccessError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You don't have access to an active business.",
        )
    except BusinessSelectionRequiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Choose a business to log in to.", "businesses": exc.businesses},
        )