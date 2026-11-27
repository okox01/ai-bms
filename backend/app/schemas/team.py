import uuid

from pydantic import BaseModel, EmailStr


class TeamMember(BaseModel):
    """One person in the business, as shown on the team page."""

    user_id: uuid.UUID
    full_name: str
    email: EmailStr
    role: str
