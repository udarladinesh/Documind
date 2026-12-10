"""User domain model and MongoDB document mapping."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr


def normalize_email(email: str) -> str:
    """Normalize an email address for consistent storage and lookup."""
    return email.strip().lower()


class UserInDB(BaseModel):
    """Internal representation of a user stored in MongoDB."""

    id: str
    name: str
    email: EmailStr
    hashed_password: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> "UserInDB":
        """Build a UserInDB instance from a raw MongoDB document."""
        return cls(
            id=str(document["_id"]),
            name=document["name"],
            email=normalize_email(document["email"]),
            hashed_password=document["hashed_password"],
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )
