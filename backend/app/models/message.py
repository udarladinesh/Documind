"""Chat message domain model, citation payload, and MongoDB mapping."""

from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class MessageRole(str, Enum):
    """Message author role within a conversation."""

    USER = "user"
    ASSISTANT = "assistant"


class CitationRecord(BaseModel):
    """Source citation stored with an assistant message."""

    document_id: str
    source: str
    page: int
    chunk_id: str
    snippet: str


class MessageInDB(BaseModel):
    """Internal representation of a conversation message stored in MongoDB."""

    id: str
    conversation_id: str
    user_id: str
    role: MessageRole
    content: str
    citations: list[CitationRecord] = Field(default_factory=list)
    created_at: datetime

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> "MessageInDB":
        """Build a MessageInDB instance from a raw MongoDB document."""
        raw_citations = document.get("citations") or []
        citations = [CitationRecord(**item) for item in raw_citations]
        return cls(
            id=str(document["_id"]),
            conversation_id=str(document["conversation_id"]),
            user_id=str(document["user_id"]),
            role=MessageRole(document["role"]),
            content=document["content"],
            citations=citations,
            created_at=document["created_at"],
        )
