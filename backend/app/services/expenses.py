import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Expense, User
from app.schemas.expenses import ExpenseIn, ExpenseOut, ExpenseSummary

CENT = Decimal("0.01")


class FutureDateError(Exception):
    """An expense cannot be dated in the future."""


class InvalidRangeError(Exception):
    """date_from is after date_to."""


def _out(expense: Expense, created_by_name: str) -> ExpenseOut:
    return ExpenseOut(
        id=expense.id,
        category=expense.category,
        amount=expense.amount,
        method=expense.method,
        expense_date=expense.expense_date,
        note=expense.note,
        created_by_name=created_by_name,
        created_at=expense.created_at,
    )


def record_expense(db: Session, tenant_id: uuid.UUID, user: User, data: ExpenseIn) -> ExpenseOut:
    today = business_today()
    if data.expense_date is not None and data.expense_date > today:
        raise FutureDateError
    expense = Expense(
        tenant_id=tenant_id,
        category=data.category,
        amount=data.amount,
        method=data.method,
        expense_date=data.expense_date or today,
        note=data.note,
        created_by=user.id,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)
    return _out(expense, user.full_name)


def list_expenses(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    category: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ExpenseOut]:
    query = (
        select(Expense, User.full_name)
        .join(User, User.id == Expense.created_by)
        .where(Expense.tenant_id == tenant_id)
    )
    if category is not None:
        query = query.where(Expense.category == category)
    if date_from is not None:
        query = query.where(Expense.expense_date >= date_from)
    if date_to is not None:
        query = query.where(Expense.expense_date <= date_to)
    query = query.order_by(Expense.expense_date.desc(), Expense.created_at.desc())
    rows = db.execute(query.limit(limit).offset(offset)).all()
    return [_out(expense, name) for expense, name in rows]


def summarize_expenses(
    db: Session, tenant_id: uuid.UUID, date_from: date | None, date_to: date | None
) -> ExpenseSummary:
    """Totals per category. Defaults to the current month so far (Dhaka time)."""
    today = business_today()
    date_to = date_to or today
    date_from = date_from or date_to.replace(day=1)
    if date_from > date_to:
        raise InvalidRangeError

    rows = db.execute(
        select(Expense.category, func.sum(Expense.amount))
        .where(
            Expense.tenant_id == tenant_id,
            Expense.expense_date >= date_from,
            Expense.expense_date <= date_to,
        )
        .group_by(Expense.category)
        .order_by(func.sum(Expense.amount).desc(), Expense.category)
    ).all()
    by_category = {category: Decimal(total).quantize(CENT) for category, total in rows}
    total = sum(by_category.values(), Decimal("0.00"))
    return ExpenseSummary(
        date_from=date_from, date_to=date_to, total=total, by_category=by_category
    )
