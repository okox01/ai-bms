from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentContext, require_roles
from app.core.database import get_db
from app.schemas.imports import ImportResult
from app.services.imports import (
    ImportConflictError,
    ImportRejectedError,
    import_parties,
    import_products,
    party_template,
    product_template,
)
from app.services.spreadsheet import SpreadsheetError

router = APIRouter(prefix="/import", tags=["import"])

MAX_FILE_BYTES = 2 * 1024 * 1024  # 2 MB is thousands of rows; anything bigger is suspicious
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
OWNER_OR_MANAGER = require_roles("owner", "manager")

ERROR_RESPONSES = {
    409: {"description": "Something with the same name, SKU or phone was saved meanwhile."},
    413: {"description": "File larger than 2 MB."},
    422: {"description": "Unreadable file, or rows with problems. Nothing was saved."},
}


def _read_upload(file: UploadFile) -> bytes:
    content = file.file.read(MAX_FILE_BYTES + 1)  # read one byte extra to detect "too big"
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File is too large. The limit is 2 MB.",
        )
    return content


def _run(import_function, *args) -> ImportResult:
    """Turn the service's exceptions into clear HTTP answers."""
    try:
        return import_function(*args)
    except SpreadsheetError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from None
    except ImportRejectedError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "Nothing was imported. Fix these rows and upload the file again.",
                "errors": [error.model_dump() for error in exc.errors[:100]],
            },
        ) from None
    except ImportConflictError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Someone saved a matching record while importing. Upload the file again.",
        ) from None


def _download(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type=XLSX,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/templates/products", dependencies=[Depends(OWNER_OR_MANAGER)])
def get_product_template() -> Response:
    """An Excel file with the right columns and one example row."""
    return _download(product_template(), "products-template.xlsx")


@router.get("/templates/parties", dependencies=[Depends(OWNER_OR_MANAGER)])
def get_party_template() -> Response:
    return _download(party_template(), "parties-template.xlsx")


@router.post(
    "/products",
    response_model=ImportResult,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
)
def post_products(
    file: UploadFile,
    context: CurrentContext = Depends(OWNER_OR_MANAGER),
    db: Session = Depends(get_db),
) -> ImportResult:
    """Create many products at once, with categories and opening stock. All or nothing."""
    content = _read_upload(file)
    return _run(import_products, db, context.tenant.id, context.user, content)


@router.post(
    "/parties",
    response_model=ImportResult,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
)
def post_parties(
    file: UploadFile,
    context: CurrentContext = Depends(OWNER_OR_MANAGER),
    db: Session = Depends(get_db),
) -> ImportResult:
    """Create many customers and suppliers at once. All or nothing."""
    content = _read_upload(file)
    return _run(import_parties, db, context.tenant.id, content)
