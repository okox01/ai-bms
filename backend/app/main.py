import logging

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import (
    auth,
    business,
    categories,
    expenses,
    imports,
    invoices,
    parties,
    payables,
    payments,
    products,
    purchases,
    reports,
    stock,
    team,
)
from app.core.database import get_db

logger = logging.getLogger(__name__)

app = FastAPI(title="AI-BMS API", version="0.1.0")
app.include_router(auth.router)
app.include_router(team.router)
app.include_router(business.router)
app.include_router(categories.router)
app.include_router(products.router)
app.include_router(stock.router)
app.include_router(parties.router)
app.include_router(invoices.router)
app.include_router(payments.router)
app.include_router(purchases.router)
app.include_router(payables.router)
app.include_router(expenses.router)
app.include_router(reports.router)
app.include_router(imports.router)


@app.get("/health")
def health() -> dict:
    """Liveness: is the API process running?"""
    return {"status": "ok"}


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)) -> dict:
    """Readiness: can the API actually reach the database?"""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Database health check failed")
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ok", "database": "reachable"}
