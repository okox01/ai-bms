import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Party
from app.schemas.parties import PartyCreate, PartyOut, PartyUpdate
from app.services.search import contains_pattern


class PartyNotFoundError(Exception):
    """No party with this id exists IN THIS BUSINESS."""


class DuplicatePhoneError(Exception):
    """Another party in this business already has this phone number."""


def _out(party: Party) -> PartyOut:
    return PartyOut(
        id=party.id,
        name=party.name,
        party_type=party.party_type,
        phone=party.phone,
        address=party.address,
        credit_limit=party.credit_limit,
        is_active=party.is_active,
    )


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
    party = Party(tenant_id=tenant_id, **data.model_dump())
    db.add(party)
    return _commit(db, party)


def get_party(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> PartyOut:
    return _out(_get(db, tenant_id, party_id))


def update_party(
    db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID, data: PartyUpdate
) -> PartyOut:
    party = _get(db, tenant_id, party_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(party, field, value)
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
