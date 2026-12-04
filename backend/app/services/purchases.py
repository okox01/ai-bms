import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import (
    Party,
    Payment,
    Product,
    Purchase,
    PurchaseItem,
    StockMovement,
    Tenant,
    User,
)
from app.schemas.purchases import PurchaseCreate, PurchaseItemOut, PurchaseOut, PurchaseSummary
from app.services.stock import UnknownUnitError, unit_factor

CENT = Decimal("0.01")
THREE_PLACES = Decimal("0.001")


class PurchaseNotFoundError(Exception):
    """No purchase with this id exists IN THIS BUSINESS."""


class SupplierNotFoundError(Exception):
    """The party doesn't exist in this business, is inactive, or isn't a supplier."""


class ProductUnavailableError(Exception):
    """A product doesn't exist in this business or is inactive."""


class DiscountTooLargeError(Exception):
    """The discount is bigger than the bill subtotal."""


class PaidTooMuchError(Exception):
    """More money was paid than the bill total."""


def create_purchase(
    db: Session, tenant_id: uuid.UUID, user: User, data: PurchaseCreate
) -> PurchaseOut:
    """Enter a supplier's bill: number it, add the stock, update costs. All or nothing."""
    try:
        supplier = db.scalar(
            select(Party).where(
                Party.id == data.party_id,
                Party.tenant_id == tenant_id,
                Party.is_active.is_(True),
                Party.party_type.in_(["supplier", "both"]),
            )
        )
        if supplier is None:
            raise SupplierNotFoundError

        # Same lock order as invoices: business row first, then products sorted by id.
        # Every transaction that locks several of these rows follows ONE order,
        # so a purchase and an invoice can never deadlock each other.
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

        lines = []
        for line in data.items:
            product = products[line.product_id]
            factor = unit_factor(db, product, line.unit)
            quantity = (line.quantity * factor).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)
            # Exactly what the supplier's bill says.
            line_total = (line.quantity * line.price_per_unit).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            # What ONE base unit (one piece) cost us, rounded to the paisa.
            unit_cost = (line_total / quantity).quantize(CENT, rounding=ROUND_HALF_UP)
            lines.append((line, product, quantity, line_total, unit_cost))

        subtotal = sum((line_total for _, _, _, line_total, _ in lines), Decimal(0))
        if data.discount > subtotal:
            raise DiscountTooLargeError
        total = subtotal - data.discount
        if data.paid_amount > total:
            raise PaidTooMuchError

        purchase = Purchase(
            tenant_id=tenant_id,
            purchase_no=tenant.next_purchase_no,
            party_id=supplier.id,
            supplier_bill_no=data.supplier_bill_no,
            purchase_date=business_today(),
            subtotal=subtotal,
            discount=data.discount,
            total=total,
            note=data.note,
            created_by=user.id,
        )
        tenant.next_purchase_no += 1
        db.add(purchase)
        db.flush()  # purchase.id is needed by its lines, ledger rows and payment

        for line, product, quantity, line_total, unit_cost in lines:
            db.add(
                PurchaseItem(
                    tenant_id=tenant_id,
                    purchase_id=purchase.id,
                    product_id=product.id,
                    unit_name=line.unit or product.base_unit,
                    unit_quantity=line.quantity,
                    price_per_unit=line.price_per_unit,
                    line_total=line_total,
                    quantity=quantity,
                )
            )
            db.add(
                StockMovement(
                    tenant_id=tenant_id,
                    product_id=product.id,
                    movement_type="purchase",
                    quantity=quantity,
                    unit_cost=unit_cost,
                    note=f"Purchase #{purchase.purchase_no}",
                    purchase_id=purchase.id,
                    created_by=user.id,
                )
            )
            # "Last purchase cost": the product's cost becomes what we just paid,
            # so profit on future sales is measured against the current price.
            product.cost_price = unit_cost

        if data.paid_amount > 0:
            db.add(
                Payment(
                    tenant_id=tenant_id,
                    party_id=supplier.id,
                    direction="out",
                    method=data.payment_method,
                    amount=data.paid_amount,
                    payment_date=purchase.purchase_date,
                    reference=data.payment_reference,
                    note=f"Paid with purchase #{purchase.purchase_no}",
                    purchase_id=purchase.id,
                    created_by=user.id,
                )
            )
        db.commit()  # everything above is saved together, and all locks are released
    except (
        SupplierNotFoundError,
        ProductUnavailableError,
        UnknownUnitError,
        DiscountTooLargeError,
        PaidTooMuchError,
    ):
        db.rollback()  # undo everything, including the purchase number
        raise

    return get_purchase(db, tenant_id, purchase.id)


def get_purchase(db: Session, tenant_id: uuid.UUID, purchase_id: uuid.UUID) -> PurchaseOut:
    row = db.execute(
        select(Purchase, Party.name, User.full_name)
        .join(Party, Party.id == Purchase.party_id)
        .join(User, User.id == Purchase.created_by)
        .where(Purchase.id == purchase_id, Purchase.tenant_id == tenant_id)
    ).first()
    if row is None:
        raise PurchaseNotFoundError
    purchase, party_name, created_by_name = row

    paid = db.scalar(
        select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.tenant_id == tenant_id, Payment.purchase_id == purchase.id
        )
    )
    items = db.execute(
        select(PurchaseItem, Product.name)
        .join(Product, Product.id == PurchaseItem.product_id)
        .where(PurchaseItem.tenant_id == tenant_id, PurchaseItem.purchase_id == purchase.id)
        .order_by(Product.name)
    ).all()

    return PurchaseOut(
        id=purchase.id,
        purchase_no=purchase.purchase_no,
        party_id=purchase.party_id,
        party_name=party_name,
        supplier_bill_no=purchase.supplier_bill_no,
        purchase_date=purchase.purchase_date,
        status=purchase.status,
        subtotal=purchase.subtotal,
        discount=purchase.discount,
        total=purchase.total,
        paid_at_purchase=Decimal(paid).quantize(CENT),
        note=purchase.note,
        created_by_name=created_by_name,
        created_at=purchase.created_at,
        items=[
            PurchaseItemOut(
                product_id=item.product_id,
                product_name=product_name,
                unit_name=item.unit_name,
                unit_quantity=item.unit_quantity,
                price_per_unit=item.price_per_unit,
                line_total=item.line_total,
                quantity=item.quantity,
            )
            for item, product_name in items
        ],
    )


def list_purchases(
    db: Session,
    tenant_id: uuid.UUID,
    *,
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[PurchaseSummary]:
    query = (
        select(Purchase, Party.name)
        .join(Party, Party.id == Purchase.party_id)
        .where(Purchase.tenant_id == tenant_id)
    )
    if party_id is not None:
        query = query.where(Purchase.party_id == party_id)
    if date_from is not None:
        query = query.where(Purchase.purchase_date >= date_from)
    if date_to is not None:
        query = query.where(Purchase.purchase_date <= date_to)
    query = query.order_by(Purchase.purchase_no.desc()).limit(limit).offset(offset)

    return [
        PurchaseSummary(
            id=purchase.id,
            purchase_no=purchase.purchase_no,
            party_id=purchase.party_id,
            party_name=party_name,
            supplier_bill_no=purchase.supplier_bill_no,
            purchase_date=purchase.purchase_date,
            status=purchase.status,
            total=purchase.total,
        )
        for purchase, party_name in db.execute(query).all()
    ]
