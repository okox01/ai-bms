import uuid

from pydantic import BaseModel, Field, field_validator


class CategoryIn(BaseModel):
    """What the client sends to create or rename a category."""

    name: str = Field(min_length=1, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class CategoryOut(BaseModel):
    """A category as the API returns it."""

    id: uuid.UUID
    name: str
