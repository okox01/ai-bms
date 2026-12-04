import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class ProductProfit(BaseModel):
    """How much one product earned in the period (before invoice-level discounts)."""

    product_id: uuid.UUID
    name: str
    quantity_sold: Decimal
    revenue: Decimal
    cost: Decimal
    profit: Decimal


class ProfitReport(BaseModel):
    """Did the business make money between date_from and date_to?"""

    date_from: date
    date_to: date
    invoice_count: int
    gross_sales: Decimal  # before discounts
    discounts: Decimal
    net_sales: Decimal  # what customers were actually charged
    cost_of_goods_sold: Decimal  # what the sold items cost us, frozen at the moment of sale
    gross_profit: Decimal  # net_sales - cost_of_goods_sold
    expenses: Decimal
    net_profit: Decimal  # gross_profit - expenses
    top_products: list[ProductProfit]
