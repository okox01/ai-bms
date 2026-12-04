import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, get_current_context, require_roles
from app.core.database import get_db
from app.schemas.invoices import InvoiceCancel, InvoiceCreate, InvoiceOut, InvoiceSummary
from app.services.invoices import (
    AlreadyCancelledError,
    CreditLimitExceededError,
    CustomerNotFoundError,
    DiscountTooLargeError,
    InsufficientStockError,
    InvoiceNotFoundError,
    PaidTooMuchError,
    ProductUnavailableError,
    cancel_invoice,
    create_invoice,
    get_invoice,
    list_invoices,
)
from app.services.printing import render_invoice
from app.services.stock import UnknownUnitError

router = APIRouter(prefix="/invoices", tags=["invoices"])


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


@router.post(
    "",
    response_model=InvoiceOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"description": "Not enough stock, or the customer's credit limit is reached."},
        422: {"description": "Invalid input, unknown customer, product or unit."},
    },
)
def post_invoice(
    data: InvoiceCreate,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Create a sale. Every role may sell."""
    try:
        return create_invoice(db, context.tenant.id, context.user, data)
    except CustomerNotFoundError:
        raise _unprocessable("Customer not found.") from None
    except ProductUnavailableError:
        raise _unprocessable("A product was not found or is inactive.") from None
    except UnknownUnitError as exc:
        raise _unprocessable(f"No unit called '{exc}' for this product.") from None
    except DiscountTooLargeError:
        raise _unprocessable("The discount cannot be larger than the subtotal.") from None
    except PaidTooMuchError:
        raise _unprocessable("The amount paid cannot be more than the invoice total.") from None
    except CreditLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "This sale would exceed the customer's credit limit.",
                "balance": str(exc.balance),
                "credit_limit": str(exc.credit_limit),
                "available": str(exc.available),
            },
        ) from None
    except InsufficientStockError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Not enough stock.",
                "product": exc.product_name,
                "available": str(exc.available),
            },
        ) from None


@router.get("", response_model=list[InvoiceSummary])
def get_invoices(
    party_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[InvoiceSummary]:
    """Invoices of the current business, newest first."""
    return list_invoices(
        db,
        context.tenant.id,
        party_id=party_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{invoice_id}", response_model=InvoiceOut, responses={404: {"description": "Not found."}}
)
def get_one_invoice(
    invoice_id: uuid.UUID,
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    try:
        return get_invoice(db, context.tenant.id, invoice_id)
    except InvoiceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found."
        ) from None


@router.post(
    "/{invoice_id}/cancel",
    response_model=InvoiceOut,
    responses={
        404: {"description": "Not found."},
        409: {"description": "Already cancelled."},
    },
)
def post_cancel(
    invoice_id: uuid.UUID,
    data: InvoiceCancel,
    context: CurrentContext = Depends(require_roles("owner", "manager")),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    """Cancel an invoice: its stock goes back and it no longer counts as baki.

    Owners and managers only. The invoice keeps its number and stays visible as cancelled.
    """
    try:
        return cancel_invoice(db, context.tenant.id, context.user, invoice_id, data)
    except InvoiceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found."
        ) from None
    except AlreadyCancelledError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This invoice is already cancelled."
        ) from None


@router.get(
    "/{invoice_id}/print",
    response_class=HTMLResponse,
    responses={404: {"description": "Not found."}},
)
def print_invoice(
    invoice_id: uuid.UUID,
    size: Literal["a4", "80mm"] = "a4",
    context: CurrentContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """The invoice as a printable page. a4 for normal printers, 80mm for receipt printers.

    The browser prints it, or saves it as a PDF. Bangla text renders correctly.
    """
    try:
        page = render_invoice(db, context.tenant, invoice_id, size)
    except InvoiceNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found."
        ) from None
    # Customer names and dues: don't let browsers or proxies keep a copy.
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})
