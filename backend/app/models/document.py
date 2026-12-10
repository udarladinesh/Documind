"""Document domain model, processing status enum, and MongoDB mapping."""

from collections.abc import Mapping
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel


class DocumentStatus(str, Enum):
    """Lifecycle statuses for uploaded PDF document processing."""

    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class DocumentInDB(BaseModel):
    """Internal representation of a document metadata record stored in MongoDB."""

    id: str
    user_id: str
    original_filename: str
    stored_filename: str
    file_size: int
    status: DocumentStatus
    total_pages: int = 0
    total_chunks: int = 0
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> "DocumentInDB":
        """Build a DocumentInDB instance from a raw MongoDB document."""
        return cls(
            id=str(document["_id"]),
            user_id=str(document["user_id"]),
            original_filename=document["original_filename"],
            stored_filename=document["stored_filename"],
            file_size=int(document["file_size"]),
            status=DocumentStatus(document["status"]),
            total_pages=int(document.get("total_pages", 0)),
            total_chunks=int(document.get("total_chunks", 0)),
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )
