import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.core.time import business_today
from app.models import (
    Invoice,
    InvoiceItem,
    Party,
    Payment,
    Product,
    StockMovement,
    Tenant,
    User,
)
from app.schemas.invoices import (
    InvoiceCancel,
    InvoiceCreate,
    InvoiceItemOut,
    InvoiceOut,
    InvoiceSummary,
)
from app.services.ledger import customer_balance
from app.services.stock import UnknownUnitError, unit_factor

CENT = Decimal("0.01")
THREE_PLACES = Decimal("0.001")


class InvoiceNotFoundError(Exception):
    """No invoice with this id exists IN THIS BUSINESS."""


class AlreadyCancelledError(Exception):
    """This invoice has already been cancelled."""


class CustomerNotFoundError(Exception):
    """The party doesn't exist in this business, is inactive, or isn't a customer."""


class ProductUnavailableError(Exception):
    """A product doesn't exist in this business or is inactive."""


class DiscountTooLargeError(Exception):
    """The discount is bigger than the invoice subtotal."""


class PaidTooMuchError(Exception):
    """More money was handed over than the invoice total."""


class CreditLimitExceededError(Exception):
    """The unpaid part of this sale would push the customer past their credit limit."""

    def __init__(self, balance: Decimal, credit_limit: Decimal):
        super().__init__(str(balance))
        self.balance = balance
        self.credit_limit = credit_limit
        self.available = max(credit_limit - balance, Decimal("0.00"))


class InsufficientStockError(Exception):
    """A line asks for more than is in stock."""

    def __init__(self, product_name: str, available: Decimal):
        super().__init__(product_name)
        self.product_name = product_name
        self.available = available


def _stock_by_product(
    db: Session, tenant_id: uuid.UUID, product_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Decimal]:
    """Current stock of several products in ONE query."""
    rows = db.execute(
        select(StockMovement.product_id, func.sum(StockMovement.quantity))
        .where(StockMovement.tenant_id == tenant_id, StockMovement.product_id.in_(product_ids))
        .group_by(StockMovement.product_id)
    ).all()
    stock = {product_id: Decimal(0) for product_id in product_ids}
    stock.update({product_id: Decimal(total) for product_id, total in rows})
    return stock


def create_invoice(
    db: Session, tenant_id: uuid.UUID, user: User, data: InvoiceCreate
) -> InvoiceOut:
    """Issue an invoice: number it, price it, take stock out. All or nothing."""
    try:
        party = db.scalar(
            select(Party).where(
                Party.id == data.party_id,
                Party.tenant_id == tenant_id,
                Party.is_active.is_(True),
                Party.party_type.in_(["customer", "both"]),
            )
        )
        if party is None:
            raise CustomerNotFoundError

        # LOCK ORDER MATTERS: always the business row first, then products sorted by id.
        # Every invoice locks in the same order, so two invoices can never deadlock.
        tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update())

        product_ids = sorted(line.product_id for line in data.items)
        products = {
            p.id: p
            for p in db.scalars(
                select(Product)
                .where(
                    Product.tenant_id == tenant_id,
                    Product.id.in_(product_ids),
                    Product.is_active.is_(True),
                )
                .order_by(Product.id)
                .with_for_update()
            )
        }
        if len(products) != len(product_ids):
            raise ProductUnavailableError

        stock = _stock_by_product(db, tenant_id, product_ids)

        lines = []
        for line in data.items:
            product = products[line.product_id]
            factor = unit_factor(db, product, line.unit)
            quantity = (line.quantity * factor).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
            if quantity > stock[product.id]:
                raise InsufficientStockError(product.name, stock[product.id])
            line_total = (quantity * product.sale_price).quantize(CENT, rounding=ROUND_HALF_UP)
            lines.append((line, product, quantity, line_total))

        subtotal = sum((total for *_, total in lines), Decimal(0))
        if data.discount > subtotal:
            raise DiscountTooLargeError
        total = subtotal - data.discount
        if data.paid_amount > total:
            raise PaidTooMuchError

        # Credit check: only the UNPAID part of this sale adds to the baki. A customer
        # over their limit can still buy if they pay in full. The business row is locked
        # above, so no other invoice can change this customer's baki while we decide.
        unpaid = total - data.paid_amount
        if party.credit_limit is not None and unpaid > 0:
            balance = customer_balance(db, tenant_id, party.id)
            if balance + unpaid > party.credit_limit:
                raise CreditLimitExceededError(balance, party.credit_limit)

        invoice = Invoice(
            tenant_id=tenant_id,
            invoice_no=tenant.next_invoice_no,
            party_id=party.id,
            invoice_date=business_today(),
            subtotal=subtotal,
            discount=data.discount,
            total=total,
            note=data.note,
            created_by=user.id,
        )
        tenant.next_invoice_no += 1
        db.add(invoice)
        db.flush()  # invoice.id is needed by its lines and ledger rows

        for line, product, quantity, line_total in lines:
            db.add(
                InvoiceItem(
                    tenant_id=tenant_id,
                    invoice_id=invoice.id,
                    product_id=product.id,
                    unit_name=line.unit or product.base_unit,
                    unit_quantity=line.quantity,
                    quantity=quantity,
                    unit_price=product.sale_price,
                    unit_cost=product.cost_price,
                    line_total=line_total,
                )
            )
            db.add(
                StockMovement(
                    tenant_id=tenant_id,
                    product_id=product.id,
                    movement_type="sale",
                    quantity=-quantity,
                    unit_cost=product.cost_price,
                    note=f"Invoice #{invoice.invoice_no}",
                    invoice_id=invoice.id,
                    created_by=user.id,
                )
            )
        if data.paid_amount > 0:
            db.add(
                Payment(
                    tenant_id=tenant_id,
                    party_id=party.id,
                    direction="in",
                    method=data.payment_method,
                    amount=data.paid_amount,
                    payment_date=invoice.invoice_date,
                    reference=data.payment_reference,
                    note=f"Paid with invoice #{invoice.invoice_no}",
                    invoice_id=invoice.id,
                    created_by=user.id,
                )
            )
        db.commit()  # everything above is saved together, and all locks are released
    except (
        CustomerNotFoundError,
        ProductUnavailableError,
        UnknownUnitError,
        InsufficientStockError,
        DiscountTooLargeError,
        PaidTooMuchError,
        CreditLimitExceededError,
    ):
        db.rollback()  # undo everything, including the invoice number, and release locks
        raise

    return get_invoice(db, tenant_id, invoice.id)


def cancel_invoice(
    db: Session, tenant_id: uuid.UUID, user: User, invoice_id: uuid.UUID, data: InvoiceCancel
) -> InvoiceOut:
    """Cancel a posted invoice: put its stock back and remove it from the customer's baki.

    The invoice itself is kept (with its number) and marked cancelled; nothing is deleted.
    """
    # Lock the invoice so two people can't cancel it at the same moment
    # (which would put its stock back twice).
    invoice = db.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.tenant_id == tenant_id)
        .with_for_update()
    )
    if invoice is None:
        raise InvoiceNotFoundError
    if invoice.status == "cancelled":
        db.rollback()  # release the lock
        raise AlreadyCancelledError

    items = db.scalars(
        select(InvoiceItem).where(
            InvoiceItem.tenant_id == tenant_id, InvoiceItem.invoice_id == invoice.id
        )
    )
    for item in items:
        db.add(
            StockMovement(
                tenant_id=tenant_id,
                product_id=item.product_id,
                movement_type="sale_return",
                quantity=item.quantity,
                unit_cost=item.unit_cost,
                note=f"Cancelled invoice #{invoice.invoice_no}",
                invoice_id=invoice.id,
                created_by=user.id,
            )
        )
    invoice.status = "cancelled"
    invoice.cancelled_at = datetime.now(UTC)
    invoice.cancelled_by = user.id
    invoice.cancel_reason = data.reason
    db.commit()
    return get_invoice(db, tenant_id, invoice.id)


def get_invoice(db: Session, tenant_id: uuid.UUID, invoice_id: uuid.UUID) -> InvoiceOut:
    # Two different people can be linked to one invoice (who made it, who cancelled it),
    # so the users table is joined twice under different names.
    creator, canceller = aliased(User), aliased(User)
    row = db.execute(
        select(Invoice, Party.name, creator.full_name, canceller.full_name)
        .join(Party, Party.id == Invoice.party_id)
        .join(creator, creator.id == Invoice.created_by)
        .outerjoin(canceller, canceller.id == Invoice.cancelled_by)
        .where(Invoice.id == invoice_id, Invoice.tenant_id == tenant_id)
    ).first()
    if row is None:
        raise InvoiceNotFoundError
    invoice, party_name, created_by_name, cancelled_by_name = row

    paid_at_sale = db.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.tenant_id == tenant_id, Payment.invoice_id == invoice.id
        )
    )

    items = db.execute(
        select(InvoiceItem, Product.name)
        .join(Product, Product.id == InvoiceItem.product_id)
        .where(InvoiceItem.tenant_id == tenant_id, InvoiceItem.invoice_id == invoice.id)
        .order_by(Product.name)
    ).all()

    return InvoiceOut(
        id=invoice.id,
        invoice_no=invoice.invoice_no,
        party_id=invoice.party_id,
        party_name=party_name,
        invoice_date=invoice.invoice_date,
        status=invoice.status,
        subtotal=invoice.subtotal,
        discount=invoice.discount,
        total=invoice.total,
        paid_at_sale=Decimal(paid_at_sale).quantize(CENT),
        note=invoice.note,
        created_by_name=created_by_name,
        created_at=invoice.created_at,
        cancelled_at=invoice.cancelled_at,
        cancelled_by_name=cancelled_by_name,
        cancel_reason=invoice.cancel_reason,
        items=[
            InvoiceItemOut(
                product_id=item.product_id,
                product_name=product_name,
                unit_name=item.unit_name,
                unit_quantity=item.unit_quantity,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
            )
            for item, product_name in items
        ],
    )


def list_invoices(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[InvoiceSummary]:
    query = (
        select(Invoice, Party.name)
        .join(Party, Party.id == Invoice.party_id)
        .where(Invoice.tenant_id == tenant_id)
    )
    if party_id is not None:
        query = query.where(Invoice.party_id == party_id)
    if date_from is not None:
        query = query.where(Invoice.invoice_date >= date_from)
    if date_to is not None:
        query = query.where(Invoice.invoice_date <= date_to)
    query = query.order_by(Invoice.invoice_no.desc()).limit(limit).offset(offset)

    return [
        InvoiceSummary(
            id=invoice.id,
            invoice_no=invoice.invoice_no,
            party_id=invoice.party_id,
            party_name=party_name,
            invoice_date=invoice.invoice_date,
            status=invoice.status,
            total=invoice.total,
        )
        for invoice, party_name in db.execute(query).all()
    ]
