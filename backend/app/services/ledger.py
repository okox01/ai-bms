"""Customer money: payments received, baki, aging, statements and the dues list."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Integer, String, func, literal, select, union_all
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Invoice, Party, Payment, User
from app.schemas.payments import (
    Aging,
    BalanceOut,
    DueOut,
    PaymentIn,
    PaymentOut,
    StatementLine,
)

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


class CustomerNotFoundError(Exception):
    """No customer with this id exists IN THIS BUSINESS."""


class FutureDateError(Exception):
    """A payment cannot be dated in the future."""


def _customer(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> Party:
    party = db.scalar(
        select(Party).where(
            Party.id == party_id,
            Party.tenant_id == tenant_id,
            Party.party_type.in_(["customer", "both"]),
        )
    )
    if party is None:
        raise CustomerNotFoundError
    return party


def _invoiced(tenant_id: uuid.UUID):
    """Total of posted invoices per party (cancelled invoices don't count)."""
    return (
        select(Invoice.party_id, func.sum(Invoice.total).label("amount"))
        .where(Invoice.tenant_id == tenant_id, Invoice.status == "posted")
        .group_by(Invoice.party_id)
        .subquery()
    )


def _received(tenant_id: uuid.UUID):
    """Total of money received per party."""
    return (
        select(Payment.party_id, func.sum(Payment.amount).label("amount"))
        .where(Payment.tenant_id == tenant_id, Payment.direction == "in")
        .group_by(Payment.party_id)
        .subquery()
    )


def customer_balance(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> Decimal:
    """Baki = opening balance + posted invoices - payments received."""
    opening = db.scalar(
        select(Party.opening_receivable).where(Party.id == party_id, Party.tenant_id == tenant_id)
    )
    invoiced = db.scalar(
        select(func.coalesce(func.sum(Invoice.total), 0)).where(
            Invoice.tenant_id == tenant_id,
            Invoice.party_id == party_id,
            Invoice.status == "posted",
        )
    )
    received = db.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.tenant_id == tenant_id,
            Payment.party_id == party_id,
            Payment.direction == "in",
        )
    )
    # quantize: with no rows, SUM gives a plain 0; money is always shown as 0.00.
    return (Decimal(opening or 0) + Decimal(invoiced) - Decimal(received)).quantize(CENT)


def record_payment(db: Session, tenant_id: uuid.UUID, user: User, data: PaymentIn) -> PaymentOut:
    party = _customer(db, tenant_id, data.party_id)
    today = business_today()
    if data.payment_date is not None and data.payment_date > today:
        raise FutureDateError

    payment = Payment(
        tenant_id=tenant_id,
        party_id=party.id,
        direction="in",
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
    return _payment_out(payment, party.name, user.full_name)


def _payment_out(payment: Payment, party_name: str, created_by_name: str) -> PaymentOut:
    return PaymentOut(
        id=payment.id,
        party_id=payment.party_id,
        party_name=party_name,
        direction=payment.direction,
        method=payment.method,
        amount=payment.amount,
        payment_date=payment.payment_date,
        reference=payment.reference,
        note=payment.note,
        created_by_name=created_by_name,
        created_at=payment.created_at,
    )


def list_payments(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[PaymentOut]:
    query = (
        select(Payment, Party.name, User.full_name)
        .join(Party, Party.id == Payment.party_id)
        .join(User, User.id == Payment.created_by)
        .where(Payment.tenant_id == tenant_id)
    )
    if party_id is not None:
        query = query.where(Payment.party_id == party_id)
    if date_from is not None:
        query = query.where(Payment.payment_date >= date_from)
    if date_to is not None:
        query = query.where(Payment.payment_date <= date_to)
    query = query.order_by(Payment.payment_date.desc(), Payment.created_at.desc())
    rows = db.execute(query.limit(limit).offset(offset)).all()
    return [_payment_out(p, party_name, user_name) for p, party_name, user_name in rows]


def _aging(db: Session, tenant_id: uuid.UUID, party: Party, today: date) -> Aging:
    """Spread all money received over invoices, oldest first (FIFO), then age what's left.

    The opening balance is the oldest debt of all, so payments clear it first.
    """
    party_id = party.id
    debts = []
    if party.opening_receivable > 0:
        debts.append((party.opening_date, party.opening_receivable))
    debts += db.execute(
        select(Invoice.invoice_date, Invoice.total)
        .where(
            Invoice.tenant_id == tenant_id,
            Invoice.party_id == party_id,
            Invoice.status == "posted",
        )
        .order_by(Invoice.invoice_date, Invoice.invoice_no)
    ).all()
    unspent = Decimal(
        db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(
                Payment.tenant_id == tenant_id,
                Payment.party_id == party_id,
                Payment.direction == "in",
            )
        )
    )

    buckets = {"days_0_30": ZERO, "days_31_60": ZERO, "days_61_90": ZERO, "days_over_90": ZERO}
    for debt_date, amount in debts:
        covered = min(unspent, amount)
        unspent -= covered
        still_owed = amount - covered
        if still_owed == 0:
            continue
        age = (today - debt_date).days
        if age <= 30:
            key = "days_0_30"
        elif age <= 60:
            key = "days_31_60"
        elif age <= 90:
            key = "days_61_90"
        else:
            key = "days_over_90"
        buckets[key] += still_owed
    return Aging(**buckets)


def balance_of(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> BalanceOut:
    party = _customer(db, tenant_id, party_id)
    balance = customer_balance(db, tenant_id, party.id)
    available = None
    if party.credit_limit is not None:
        available = max(party.credit_limit - balance, ZERO)
    return BalanceOut(
        party_id=party.id,
        party_name=party.name,
        balance=balance,
        credit_limit=party.credit_limit,
        available_credit=available,
        aging=_aging(db, tenant_id, party, business_today()),
    )


def statement(db: Session, tenant_id: uuid.UUID, party_id: uuid.UUID) -> list[StatementLine]:
    """Every invoice and payment of one customer in date order, with a running balance."""
    party = _customer(db, tenant_id, party_id)

    invoices = select(
        Invoice.invoice_date.label("entry_date"),
        Invoice.created_at.label("created_at"),
        literal("invoice").label("kind"),
        Invoice.invoice_no.label("invoice_no"),
        literal(None, String).label("method"),
        Invoice.total.label("amount"),
    ).where(
        Invoice.tenant_id == tenant_id,
        Invoice.party_id == party.id,
        Invoice.status == "posted",
    )
    payments = select(
        Payment.payment_date.label("entry_date"),
        Payment.created_at.label("created_at"),
        literal("payment").label("kind"),
        literal(None, Integer).label("invoice_no"),
        Payment.method.label("method"),
        Payment.amount.label("amount"),
    ).where(
        Payment.tenant_id == tenant_id,
        Payment.party_id == party.id,
        Payment.direction == "in",
    )
    # UNION ALL stacks both lists into one, so they can be sorted together by date.
    entries = union_all(invoices, payments).subquery()
    rows = db.execute(select(entries).order_by(entries.c.entry_date, entries.c.created_at)).all()

    lines, running = [], ZERO
    if party.opening_receivable > 0:
        running = party.opening_receivable
        lines.append(
            StatementLine(
                entry_date=party.opening_date,
                kind="opening",
                description="Opening balance (old khata)",
                debit=running,
                credit=ZERO,
                balance=running,
            )
        )
    for row in rows:
        debit = row.amount if row.kind == "invoice" else ZERO
        credit = row.amount if row.kind == "payment" else ZERO
        running = running + debit - credit
        if row.kind == "invoice":
            description = f"Invoice #{row.invoice_no}"
        else:
            description = f"Payment ({row.method})"
        lines.append(
            StatementLine(
                entry_date=row.entry_date,
                kind=row.kind,
                description=description,
                debit=debit,
                credit=credit,
                balance=running,
            )
        )
    return lines


def dues(db: Session, tenant_id: uuid.UUID) -> list[DueOut]:
    """Every customer who owes money, biggest baki first, in ONE query."""
    invoiced, received = _invoiced(tenant_id), _received(tenant_id)
    balance = (
        Party.opening_receivable
        + func.coalesce(invoiced.c.amount, 0)
        - func.coalesce(received.c.amount, 0)
    )
    rows = db.execute(
        select(Party, balance.label("balance"))
        .outerjoin(invoiced, invoiced.c.party_id == Party.id)
        .outerjoin(received, received.c.party_id == Party.id)
        .where(Party.tenant_id == tenant_id, balance > 0)
        .order_by(balance.desc(), Party.name)
    ).all()
    return [
        DueOut(
            party_id=party.id,
            name=party.name,
            phone=party.phone,
            balance=Decimal(amount),
            credit_limit=party.credit_limit,
            over_limit=party.credit_limit is not None and amount > party.credit_limit,
        )
        for party, amount in rows
    ]
