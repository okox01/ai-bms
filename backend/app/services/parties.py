import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Party
from app.schemas.parties import (
    OpeningBalance,
    PartyCreate,
    PartyOut,
    PartyUpdate,
    opening_problem,
)
from app.services.search import contains_pattern


class PartyNotFoundError(Exception):
    """No party with this id exists IN THIS BUSINESS."""


class DuplicatePhoneError(Exception):
    """Another party in this business already has this phone number."""


class InvalidOpeningError(Exception):
    """The opening balance doesn't fit the party (wrong type, or dated in the future)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _out(party: Party) -> PartyOut:
    return PartyOut(
        id=party.id,
        name=party.name,
        party_type=party.party_type,
        phone=party.phone,
        address=party.address,
        credit_limit=party.credit_limit,
        opening_receivable=party.opening_receivable,
        opening_payable=party.opening_payable,
        opening_date=party.opening_date,
        is_active=party.is_active,
    )


def apply_opening(
    party: Party, receivable: Decimal, payable: Decimal, opening_date: date | None
) -> None:
    """Store the old-khata balance. A balance without a date is dated today."""
    today = business_today()
    if opening_date is not None and opening_date > today:
        raise InvalidOpeningError("The opening date cannot be in the future.")
    party.opening_receivable = receivable
    party.opening_payable = payable
    has_balance = receivable > 0 or payable > 0
    party.opening_date = (opening_date or today) if has_balance else None


def _get(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> Party:
    party = db.scalar(select(Party).where(Party.id == party_id, Party.tenant_id == tenant_id))
    if party is None:
        raise PartyNotFoundError
    return party


def _commit(db: Session, party: Party) -> PartyOut:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if getattr(exc.orig.diag, "constraint_name", None) == "uq_parties_tenant_id_phone":
            raise DuplicatePhoneError from exc
        raise
    db.refresh(party)
    return _out(party)


def create_party(db: Session, tenant_id: uuid.UUID, data: PartyCreate) -> PartyOut:
    party = Party(tenant_id=tenant_id, **data.model_dump(exclude=set(OpeningBalance.model_fields)))
    apply_opening(party, data.opening_receivable, data.opening_payable, data.opening_date)
    db.add(party)
    return _commit(db, party)


def get_party(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> PartyOut:
    return _out(_get(db, tenant_id, party_id))


def update_party(
    db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID, data: PartyUpdate
) -> PartyOut:
    party = _get(db, tenant_id, party_id)
    changes = data.model_dump(exclude_unset=True)
    if "party_type" in changes:
        # e.g. a customer who owes us an opening balance can't silently become a supplier.
        problem = opening_problem(
            changes["party_type"], party.opening_receivable, party.opening_payable
        )
        if problem:
            raise InvalidOpeningError(problem)
    for field, value in changes.items():
        setattr(party, field, value)
    return _commit(db, party)


def set_opening(
    db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID, data: OpeningBalance
) -> PartyOut:
    """Correct a party's opening balance. Replaces the old values entirely."""
    party = _get(db, tenant_id, party_id)
    problem = opening_problem(party.party_type, data.opening_receivable, data.opening_payable)
    if problem:
        raise InvalidOpeningError(problem)
    apply_opening(party, data.opening_receivable, data.opening_payable, data.opening_date)
    return _commit(db, party)


def list_parties(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    search: str | None = None,
    party_type: str | None = None,
    include_inactive: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[PartyOut]:
    query = select(Party).where(Party.tenant_id == tenant_id)
    if not include_inactive:
        query = query.where(Party.is_active.is_(True))
    if party_type is not None:
        # A party marked "both" is a customer AND a supplier, so it matches either filter.
        query = query.where(Party.party_type.in_([party_type, "both"]))
    if search:
        pattern = contains_pattern(search)
        query = query.where(
            or_(Party.name.ilike(pattern, escape="\\"), Party.phone.ilike(pattern, escape="\\"))
        )
    query = query.order_by(Party.name, Party.id).limit(limit).offset(offset)
    return [_out(p) for p in db.scalars(query)]
