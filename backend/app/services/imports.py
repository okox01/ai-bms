"""Bulk-create products or parties from an Excel sheet. All rows succeed, or none do."""

import uuid

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import business_today
from app.models import Category, Party, Product, StockMovement, User
from app.schemas.imports import ImportResult, PartyImportRow, ProductImportRow, RowError
from app.services.parties import apply_opening
from app.services.spreadsheet import build_template, read_rows

PRODUCT_COLUMNS = (
    "name",
    "sku",
    "category",
    "base_unit",
    "cost_price",
    "sale_price",
    "reorder_level",
    "opening_stock",
)
PRODUCT_EXAMPLE = ("Lux Soap 100g", "LUX-100", "Soap", "piece", 70, 85, 50, 1440)

PARTY_COLUMNS = (
    "name",
    "party_type",
    "phone",
    "address",
    "credit_limit",
    "opening_receivable",
    "opening_payable",
    "opening_date",
)
PARTY_EXAMPLE = (
    "Karim Store",
    "customer",
    "01712345678",
    "Mirpur 10, Dhaka",
    50000,
    12500,
    0,
    "2026-11-30",
)


class ImportConflictError(Exception):
    """Someone else saved a clashing name/SKU/phone while this import was running."""


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ImportConflictError from None


class ImportRejectedError(Exception):
    """Some rows are invalid. Nothing was saved; `errors` says what to fix."""

    def __init__(self, errors: list[RowError]):
        super().__init__(f"{len(errors)} row(s) have problems")
        self.errors = errors


def _messages(exc: ValidationError) -> str:
    """Pydantic's errors as one short line: 'sale_price: Input should be ...; name: ...'."""
    parts = []
    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"]) or "row"
        parts.append(f"{field}: {error['msg'].removeprefix('Value error, ')}")
    return "; ".join(parts)


def _validate(rows, schema) -> tuple[list[tuple[int, object]], list[RowError]]:
    valid, errors = [], []
    for row_number, record in rows:
        try:
            valid.append((row_number, schema(**record)))
        except ValidationError as exc:
            errors.append(RowError(row=row_number, message=_messages(exc)))
    return valid, errors


def _check_unique(valid, field: str, label: str, existing: set, errors: list[RowError]) -> None:
    """Flag values repeated inside the file, or already used in this business."""
    first_row: dict = {}
    for row_number, data in valid:
        value = getattr(data, field)
        if value is None:
            continue
        if value in existing:
            errors.append(RowError(row=row_number, message=f"{label} '{value}' already exists."))
        elif value in first_row:
            errors.append(
                RowError(
                    row=row_number,
                    message=(
                        f"{label} '{value}' is repeated (first used in row {first_row[value]})."
                    ),
                )
            )
        else:
            first_row[value] = row_number


def product_template() -> bytes:
    return build_template(PRODUCT_COLUMNS, PRODUCT_EXAMPLE)


def party_template() -> bytes:
    return build_template(PARTY_COLUMNS, PARTY_EXAMPLE)


def import_products(db: Session, tenant_id: uuid.UUID, user: User, content: bytes) -> ImportResult:
    rows = read_rows(content, PRODUCT_COLUMNS, required=("name",))
    valid, errors = _validate(rows, ProductImportRow)

    names = {data.name for _, data in valid}
    skus = {data.sku for _, data in valid if data.sku}
    taken_names = set(
        db.scalars(
            select(Product.name).where(Product.tenant_id == tenant_id, Product.name.in_(names))
        )
    )
    taken_skus = set(
        db.scalars(select(Product.sku).where(Product.tenant_id == tenant_id, Product.sku.in_(skus)))
    )
    _check_unique(valid, "name", "Product name", taken_names, errors)
    _check_unique(valid, "sku", "SKU", taken_skus, errors)
    if errors:
        raise ImportRejectedError(sorted(errors, key=lambda e: e.row))

    # Match categories by name, ignoring case; create the missing ones once each.
    categories = {
        c.name.lower(): c.id
        for c in db.scalars(select(Category).where(Category.tenant_id == tenant_id))
    }
    categories_created = 0
    for _, data in valid:
        if data.category and data.category.lower() not in categories:
            category = Category(tenant_id=tenant_id, name=data.category)
            db.add(category)
            db.flush()  # gives category.id
            categories[data.category.lower()] = category.id
            categories_created += 1

    for _, data in valid:
        product = Product(
            tenant_id=tenant_id,
            name=data.name,
            sku=data.sku,
            category_id=categories[data.category.lower()] if data.category else None,
            base_unit=data.base_unit,
            cost_price=data.cost_price,
            sale_price=data.sale_price,
            reorder_level=data.reorder_level,
        )
        db.add(product)
        if data.opening_stock:  # None and 0 both mean "no stock yet"
            db.flush()  # gives product.id
            db.add(
                StockMovement(
                    tenant_id=tenant_id,
                    product_id=product.id,
                    movement_type="opening",
                    quantity=data.opening_stock,
                    unit_cost=data.cost_price,
                    note="Imported from Excel",
                    created_by=user.id,
                )
            )
    _commit(db)  # one transaction: every product, category and opening stock, or nothing
    return ImportResult(created=len(valid), categories_created=categories_created)


def import_parties(db: Session, tenant_id: uuid.UUID, content: bytes) -> ImportResult:
    rows = read_rows(content, PARTY_COLUMNS, required=("name",))
    valid, errors = _validate(rows, PartyImportRow)

    phones = {data.phone for _, data in valid if data.phone}
    taken_phones = set(
        db.scalars(select(Party.phone).where(Party.tenant_id == tenant_id, Party.phone.in_(phones)))
    )
    _check_unique(valid, "phone", "Phone", taken_phones, errors)
    today = business_today()
    for row_number, data in valid:
        if data.opening_date is not None and data.opening_date > today:
            errors.append(RowError(row=row_number, message="opening_date is in the future."))
    if errors:
        raise ImportRejectedError(sorted(errors, key=lambda e: e.row))

    for _, data in valid:
        party = Party(
            tenant_id=tenant_id,
            name=data.name,
            party_type=data.party_type,
            phone=data.phone,
            address=data.address,
            credit_limit=data.credit_limit,
        )
        apply_opening(party, data.opening_receivable, data.opening_payable, data.opening_date)
        db.add(party)
    _commit(db)
    return ImportResult(created=len(valid))
