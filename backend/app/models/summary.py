"""Cached document summary domain model and MongoDB mapping."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SectionSummaryRecord(BaseModel):
    """Section-level summary entry with preserved page references."""

    title: str
    summary: str
    pages: list[int] = Field(default_factory=list)


class DocumentSummaryInDB(BaseModel):
    """Cached structured summary for a processed document stored in MongoDB."""

    id: str
    document_id: str
    user_id: str
    original_filename: str
    full_summary: str
    key_points: list[str] = Field(default_factory=list)
    section_summaries: list[SectionSummaryRecord] = Field(default_factory=list)
    total_pages: int
    strategy: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_mongo(cls, document: Mapping[str, Any]) -> "DocumentSummaryInDB":
        """Build a DocumentSummaryInDB instance from a raw MongoDB document."""
        raw_sections = document.get("section_summaries") or []
        sections = [SectionSummaryRecord(**sec) for sec in raw_sections]
        return cls(
            id=str(document["_id"]),
            document_id=str(document["document_id"]),
            user_id=str(document["user_id"]),
            original_filename=document["original_filename"],
            full_summary=document["full_summary"],
            key_points=list(document.get("key_points") or []),
            section_summaries=sections,
            total_pages=int(document.get("total_pages", 0)),
            strategy=str(document.get("strategy", "single_pass")),
            created_at=document["created_at"],
            updated_at=document["updated_at"],
        )
