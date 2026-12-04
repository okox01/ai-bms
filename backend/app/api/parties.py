import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.parties import OpeningBalance, PartyCreate, PartyOut, PartyUpdate
from app.services.parties import (
    DuplicatePhoneError,
    InvalidOpeningError,
    PartyNotFoundError,
    create_party,
    get_party,
    list_parties,
    set_opening,
    update_party,
)

router = APIRouter(prefix="/parties", tags=["parties"])

NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Party not found.")
DUPLICATE_PHONE = HTTPException(
    status_code=status.HTTP_409_CONFLICT,
    detail="Another customer or supplier already has this phone number.",
)


def invalid_opening(exc: InvalidOpeningError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.message)


@router.post(
    "",
    response_model=PartyOut,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Phone number already used."}},
)
def post_party(
    data: PartyCreate,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PartyOut:
    """Add a customer or supplier. Owners and managers only."""
    try:
        return create_party(db, context.tenant.id, data)
    except DuplicatePhoneError:
        raise DUPLICATE_PHONE from None
    except InvalidOpeningError as exc:
        raise invalid_opening(exc) from None


@router.get("", response_model=list[PartyOut])
def get_parties(
    q: str | None = Query(default=None, max_length=100, description="Search name or phone"),
    party_type: Literal["customer", "supplier"] | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[PartyOut]:
    """Customers and suppliers of the current business, sorted by name."""
    return list_parties(
        db,
        context.tenant.id,
        search=q,
        party_type=party_type,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )


@router.get("/{party_id}", response_model=PartyOut, responses={404: {"description": "Not found."}})
def get_one_party(
    party_id: uuid.UUID,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> PartyOut:
    try:
        return get_party(db, context.tenant.id, party_id)
    except PartyNotFoundError:
        raise NOT_FOUND from None


@router.patch(
    "/{party_id}",
    response_model=PartyOut,
    responses={404: {"description": "Not found."}, 409: {"description": "Phone already used."}},
)
def patch_party(
    party_id: uuid.UUID,
    data: PartyUpdate,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> PartyOut:
    """Change some fields of a customer or supplier. Owners and managers only."""
    try:
        return update_party(db, context.tenant.id, party_id, data)
    except PartyNotFoundError:
        raise NOT_FOUND from None
    except DuplicatePhoneError:
        raise DUPLICATE_PHONE from None
    except InvalidOpeningError as exc:
        raise invalid_opening(exc) from None


@router.put(
    "/{party_id}/opening",
    response_model=PartyOut,
    responses={404: {"description": "Not found."}, 422: {"description": "Invalid balance."}},
)
def put_opening(
    party_id: uuid.UUID,
    data: OpeningBalance,
    context: CurrentContext = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> PartyOut:
    """Correct the old-khata balance of a customer or supplier. Owner only.

    This changes every balance computed from it, so only the owner may do it.
    """
    try:
        return set_opening(db, context.tenant.id, party_id, data)
    except PartyNotFoundError:
        raise NOT_FOUND from None
    except InvalidOpeningError as exc:
        raise invalid_opening(exc) from None
