import uuid
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Product, ProductUnit, StockMovement, User
from app.models.stock_movement import STOCK_OUT
from app.schemas.stock import MovementIn, MovementOut, StockLevel

THREE_PLACES = Decimal("0.001")


class ProductNotFoundError(Exception):
    """No product with this id exists IN THIS BUSINESS."""


class UnknownUnitError(Exception):
    """The product has no unit with this name."""


class InsufficientStockError(Exception):
    """This movement would make stock negative."""

    def __init__(self, available: Decimal):
        super().__init__(str(available))
        self.available = available


def _current_stock(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
            StockMovement.tenant_id == tenant_id, StockMovement.product_id == product_id
        )
    )
    return Decimal(total)


def unit_factor(db: Session, product: Product, unit: str | None) -> Decimal:
    """How many base units one `unit` holds. The base unit itself is 1."""
    if unit is None or unit.lower() == product.base_unit.lower():
        return Decimal(1)
    factor = db.scalar(
        select(ProductUnit.factor).where(
            ProductUnit.product_id == product.id, func.lower(ProductUnit.name) == unit.lower()
        )
    )
    if factor is None:
        raise UnknownUnitError(unit)
    return factor


def _movement_out(movement: StockMovement, created_by_name: str) -> MovementOut:
    return MovementOut(
        id=movement.id,
        product_id=movement.product_id,
        movement_type=movement.movement_type,
        quantity=movement.quantity,
        unit_cost=movement.unit_cost,
        note=movement.note,
        created_by=movement.created_by,
        created_by_name=created_by_name,
        created_at=movement.created_at,
    )


def record_movement(db: Session, tenant_id: uuid.UUID, user: User, data: MovementIn) -> MovementOut:
    """Add one row to the ledger, refusing anything that would make stock negative."""
    # Lock this product's row until we commit. A second request for the SAME product
    # waits here, so two simultaneous stock-outs can't both pass the check below.
    product = db.scalar(
        select(Product)
        .where(Product.id == data.product_id, Product.tenant_id == tenant_id)
        .with_for_update()
    )
    if product is None:
        raise ProductNotFoundError

    base_quantity = (data.quantity * unit_factor(db, product, data.unit)).quantize(
        THREE_PLACES, rounding=ROUND_HALF_UP
    )
    if data.movement_type in STOCK_OUT:
        base_quantity = -base_quantity

    available = _current_stock(db, tenant_id, product.id)
    if available + base_quantity < 0:
        db.rollback()  # release the lock
        raise InsufficientStockError(available)

    movement = StockMovement(
        tenant_id=tenant_id,
        product_id=product.id,
        movement_type=data.movement_type,
        quantity=base_quantity,
        unit_cost=data.unit_cost,
        note=data.note,
        created_by=user.id,
    )
    db.add(movement)
    db.commit()  # saves the row AND releases the lock
    db.refresh(movement)
    return _movement_out(movement, user.full_name)


def stock_levels(db: Session, tenant_id: uuid.UUID, low_only: bool = False) -> list[StockLevel]:
    """Current stock of every active product, computed from the ledger in ONE query."""
    quantity = func.coalesce(func.sum(StockMovement.quantity), 0)
    rows = db.execute(
        select(Product, quantity)
        .outerjoin(
            StockMovement,
            (StockMovement.product_id == Product.id) & (StockMovement.tenant_id == tenant_id),
        )
        .where(Product.tenant_id == tenant_id, Product.is_active.is_(True))
        .group_by(Product.id)
        .order_by(Product.name, Product.id)
    ).all()

    levels = []
    for product, qty in rows:
        qty = Decimal(qty).quantize(THREE_PLACES)
        is_low = product.reorder_level is not None and qty <= product.reorder_level
        if low_only and not is_low:
            continue
        levels.append(
            StockLevel(
                product_id=product.id,
                name=product.name,
                base_unit=product.base_unit,
                quantity=qty,
                reorder_level=product.reorder_level,
                is_low=is_low,
            )
        )
    return levels


def product_history(
    db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, limit: int, offset: int
) -> list[MovementOut]:
    """One product's movements, newest first, with who recorded each."""
    exists = db.scalar(
        select(Product.id).where(Product.id == product_id, Product.tenant_id == tenant_id)
    )
    if exists is None:
        raise ProductNotFoundError

    rows = db.execute(
        select(StockMovement, User.full_name)
        .join(User, User.id == StockMovement.created_by)
        .where(StockMovement.tenant_id == tenant_id, StockMovement.product_id == product_id)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return [_movement_out(movement, name) for movement, name in rows]
