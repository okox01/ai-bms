import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import normalize_bd_phone, strip_text


class BusinessOut(BaseModel):
    id: uuid.UUID
    name: str
    phone: str | None
    address: str | None


class BusinessUpdate(BaseModel):
    """Only the fields sent are changed. Send null to clear phone or address."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = None
    address: str | None = Field(default=None, max_length=300)

    _strip = field_validator("name", "phone", "address", mode="before")(strip_text)
    _phone = field_validator("phone")(normalize_bd_phone)

    @field_validator("address")
    @classmethod
    def blank_address_means_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def name_cannot_be_cleared(self) -> "BusinessUpdate":
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be empty.")
        return self
