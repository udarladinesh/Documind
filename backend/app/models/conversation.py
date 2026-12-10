"""Conversation domain model and MongoDB mapping."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class ConversationInDB(BaseModel):
    """Internal representation of a chat conversation stored in MongoDB."""

    id: str
    user_id: str
    title: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> "ConversationInDB":
        """Build a ConversationInDB instance from a raw MongoDB document."""
        return cls(
            id=str(document["_id"]),
            user_id=str(document["user_id"]),
            title=document["title"],
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )
