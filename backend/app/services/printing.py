"""Printable invoices as HTML pages: the browser prints them, or saves them as PDF."""

import uuid
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Party, Tenant
from app.services.invoices import get_invoice
from app.services.ledger import customer_balance

CENT = Decimal("0.01")

# autoescape: a product named "<script>..." is printed as text, never run as code.
templates = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent.parent / "templates"),
    autoescape=select_autoescape(["html"]),
)


def format_taka(value) -> str:
    """Bangladeshi digit grouping: 1234567.5 -> '12,34,567.50' (lakh and crore)."""
    value = Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    whole, fraction = f"{abs(value):.2f}".split(".")
    if len(whole) > 3:
        head, groups = whole[:-3], [whole[-3:]]
        while head:
            groups.insert(0, head[-2:])  # after the first 3 digits, groups of 2
            head = head[:-2]
        whole = ",".join(groups)
    return f"{sign}{whole}.{fraction}"


def format_quantity(value) -> str:
    """10.000 -> '10', 2.500 -> '2.5'."""
    return f"{Decimal(value).normalize():f}"


templates.filters["taka"] = format_taka
templates.filters["qty"] = format_quantity


def render_invoice(db: Session, tenant: Tenant, invoice_id: uuid.UUID, size: str) -> str:
    invoice = get_invoice(db, tenant.id, invoice_id)  # raises InvoiceNotFoundError
    party = db.scalar(
        select(Party).where(Party.id == invoice.party_id, Party.tenant_id == tenant.id)
    )
    return templates.get_template("invoice.html").render(
        business=tenant,
        invoice=invoice,
        party=party,
        due_on_invoice=invoice.total - invoice.paid_at_sale,
        # A cancelled invoice is no longer owed, so its total due isn't shown.
        total_due=customer_balance(db, tenant.id, party.id) if invoice.status == "posted" else None,
        printed_on=business_today(),
        size=size,
    )
