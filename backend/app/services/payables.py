"""Supplier money: payments made to suppliers and what the business owes them."""

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Party, Payment, Purchase, User
from app.schemas.payments import PayableOut, PaymentOut, SupplierPaymentIn
from app.services.ledger import FutureDateError

CENT = Decimal("0.01")


class SupplierNotFoundError(Exception):
    """No supplier with this id exists IN THIS BUSINESS."""


def _supplier(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> Party:
    party = db.scalar(
        select(Party).where(
            Party.id == party_id,
            Party.tenant_id == tenant_id,
            Party.party_type.in_(["supplier", "both"]),
        )
    )
    if party is None:
        raise SupplierNotFoundError
    return party


def _purchased(tenant_id: uuid.UUID):
    """Total of posted purchases per supplier."""
    return (
        select(Purchase.party_id, func.sum(Purchase.total).label("amount"))
        .where(Purchase.tenant_id == tenant_id, Purchase.status == "posted")
        .group_by(Purchase.party_id)
        .subquery()
    )


def _paid_out(tenant_id: uuid.UUID):
    """Total of money paid OUT per supplier."""
    return (
        select(Payment.party_id, func.sum(Payment.amount).label("amount"))
        .where(Payment.tenant_id == tenant_id, Payment.direction == "out")
        .group_by(Payment.party_id)
        .subquery()
    )


def _payable_query(tenant_id: uuid.UUID):
    purchased, paid = _purchased(tenant_id), _paid_out(tenant_id)
    balance = (
        Party.opening_payable
        + func.coalesce(purchased.c.amount, 0)
        - func.coalesce(paid.c.amount, 0)
    )
    query = (
        select(Party, balance.label("balance"))
        .outerjoin(purchased, purchased.c.party_id == Party.id)
        .outerjoin(paid, paid.c.party_id == Party.id)
        .where(Party.tenant_id == tenant_id)
    )
    return query, balance


def _out(party: Party, amount) -> PayableOut:
    return PayableOut(
        party_id=party.id,
        name=party.name,
        phone=party.phone,
        balance=Decimal(amount).quantize(CENT),
    )


def payable_of(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> PayableOut:
    """What we owe one supplier = opening balance + posted purchases - payments made to them."""
    party = _supplier(db, tenant_id, party_id)
    query, _ = _payable_query(tenant_id)
    _, amount = db.execute(query.where(Party.id == party.id)).one()
    return _out(party, amount)


def payables(db: Session, tenant_id: uuid.UUID) -> list[PayableOut]:
    """Every supplier we owe money to, biggest amount first, in ONE query."""
    query, balance = _payable_query(tenant_id)
    rows = db.execute(query.where(balance > 0).order_by(balance.desc(), Party.name)).all()
    return [_out(party, amount) for party, amount in rows]


def pay_supplier(
    db: Session, tenant_id: uuid.UUID, user: User, data: SupplierPaymentIn
) -> PaymentOut:
    party = _supplier(db, tenant_id, data.party_id)
    today = business_today()
    if data.payment_date is not None and data.payment_date > today:
        raise FutureDateError

    payment = Payment(
        tenant_id=tenant_id,
        party_id=party.id,
        direction="out",
        method=data.method,
        amount=data.amount,
        payment_date=data.payment_date or today,
        reference=data.reference,
        note=data.note,
        created_by=user.id,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return PaymentOut(
        id=payment.id,
        party_id=payment.party_id,
        party_name=party.name,
        direction=payment.direction,
        method=payment.method,
        amount=payment.amount,
        payment_date=payment.payment_date,
        reference=payment.reference,
        note=payment.note,
        created_by_name=user.full_name,
        created_at=payment.created_at,
    )
