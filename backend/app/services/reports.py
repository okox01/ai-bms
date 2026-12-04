import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Expense, Invoice, InvoiceItem, Product
from app.schemas.reports import ProductProfit, ProfitReport

CENT = Decimal("0.01")
THREE_PLACES = Decimal("0.001")


class InvalidRangeError(Exception):
    """date_from is after date_to."""


def _money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def profit_report(
    db: Session,
    tenant_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    top: int = 5,
) -> ProfitReport:
    """Sales, cost of goods sold, expenses and profit. Defaults to this month so far."""
    date_to = date_to or business_today()
    date_from = date_from or date_to.replace(day=1)
    if date_from > date_to:
        raise InvalidRangeError

    # Only posted invoices in the period count. Cancelled ones drop out automatically.
    in_period = (
        Invoice.tenant_id == tenant_id,
        Invoice.status == "posted",
        Invoice.invoice_date >= date_from,
        Invoice.invoice_date <= date_to,
    )

    count, gross_sales, discounts, net_sales = db.execute(
        select(
            func.count(Invoice.id),
            func.coalesce(func.sum(Invoice.subtotal), 0),
            func.coalesce(func.sum(Invoice.discount), 0),
            func.coalesce(func.sum(Invoice.total), 0),
        ).where(*in_period)
    ).one()

    # Each line froze unit_cost at the moment of sale, so this is exact even if
    # cost prices have changed since.
    line_cost = InvoiceItem.quantity * InvoiceItem.unit_cost
    cost_of_goods_sold = db.scalar(
        select(func.coalesce(func.sum(line_cost), 0))
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .where(InvoiceItem.tenant_id == tenant_id, *in_period)
    )

    expenses = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.tenant_id == tenant_id,
            Expense.expense_date >= date_from,
            Expense.expense_date <= date_to,
        )
    )

    profit = func.sum(InvoiceItem.line_total) - func.sum(line_cost)
    product_rows = db.execute(
        select(
            Product.id,
            Product.name,
            func.sum(InvoiceItem.quantity),
            func.sum(InvoiceItem.line_total),
            func.sum(line_cost),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .join(Product, Product.id == InvoiceItem.product_id)
        .where(InvoiceItem.tenant_id == tenant_id, *in_period)
        .group_by(Product.id, Product.name)
        .order_by(profit.desc(), Product.name)
        .limit(top)
    ).all()

    net_sales, cost_of_goods_sold = _money(net_sales), _money(cost_of_goods_sold)
    gross_profit = net_sales - cost_of_goods_sold
    expenses = _money(expenses)
    return ProfitReport(
        date_from=date_from,
        date_to=date_to,
        invoice_count=count,
        gross_sales=_money(gross_sales),
        discounts=_money(discounts),
        net_sales=net_sales,
        cost_of_goods_sold=cost_of_goods_sold,
        gross_profit=gross_profit,
        expenses=expenses,
        net_profit=gross_profit - expenses,
        top_products=[
            ProductProfit(
                product_id=product_id,
                name=name,
                quantity_sold=Decimal(quantity).quantize(THREE_PLACES),
                revenue=_money(revenue),
                cost=_money(cost),
                profit=_money(revenue) - _money(cost),
            )
            for product_id, name, quantity, revenue, cost in product_rows
        ],
    )
