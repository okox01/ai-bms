from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.auth import SignupRequest, SignupResponse
from app.services.auth import EmailAlreadyRegisteredError, signup_business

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