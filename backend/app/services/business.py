from sqlalchemy.orm import Session

from app.models import Tenant
from app.schemas.business import BusinessOut, BusinessUpdate


def business_out(tenant: Tenant) -> BusinessOut:
    return BusinessOut(id=tenant.id, name=tenant.name, phone=tenant.phone, address=tenant.address)


def update_business(db: Session, tenant: Tenant, data: BusinessUpdate) -> BusinessOut:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(tenant, field, value)
    db.commit()
    return business_out(tenant)
