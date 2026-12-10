"""Pydantic schemas for summarization, comparison, suggestions, and exports."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.schemas.chat import CitationSchema


class SummarizeDocumentRequest(BaseModel):
    """Optional request body for generating or refreshing a document summary."""

    force_refresh: bool = False


class SectionSummarySchema(BaseModel):
    """Structured section-wise summary with page references."""

    title: str
    summary: str
    pages: list[int] = Field(default_factory=list)


class DocumentSummaryResponse(BaseModel):
    """Full summary, key points, and section summaries for a document."""

    document_id: str
    original_filename: str
    full_summary: str
    key_points: list[str]
    section_summaries: list[SectionSummarySchema]
    total_pages: int
    strategy: str
    cached: bool
    created_at: datetime
    updated_at: datetime


class CompareDocumentsRequest(BaseModel):
    """Request payload for comparing two or more owned documents."""

    document_ids: list[str] = Field(min_length=2)
    focus_topic: str | None = Field(default=None, max_length=500)

    @field_validator("document_ids")
    @classmethod
    def validate_document_ids(cls, value: list[str]) -> list[str]:
        """Deduplicate document IDs and enforce reasonable comparison bounds."""
        deduped: list[str] = []
        seen: set[str] = set()
        for raw_id in value:
            cleaned = raw_id.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                deduped.append(cleaned)

        if len(deduped) < 2:
            raise ValueError("Please provide at least two distinct document IDs.")
        if len(deduped) > settings.COMPARE_MAX_DOCUMENTS:
            raise ValueError(
                f"Cannot compare more than {settings.COMPARE_MAX_DOCUMENTS} documents at once."
            )
        return deduped

    @field_validator("focus_topic")
    @classmethod
    def clean_focus_topic(cls, value: str | None) -> str | None:
        """Trim optional focus topic."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ComparedDocumentInfo(BaseModel):
    """Summary metadata for each document included in a comparison."""

    id: str
    original_filename: str
    total_pages: int


class ComparisonFindingSchema(BaseModel):
    """A single finding (common topic, difference, or conflict) with citations."""

    title: str
    details: str
    citations: list[CitationSchema] = Field(default_factory=list)


class CompareDocumentsResponse(BaseModel):
    """Structured multi-document comparison response."""

    compared_documents: list[ComparedDocumentInfo]
    summary: str
    common_topics: list[ComparisonFindingSchema]
    key_differences: list[ComparisonFindingSchema]
    conflicting_statements: list[ComparisonFindingSchema]
    insufficient_evidence_notes: list[str]


class SuggestedQuestionsResponse(BaseModel):
    """Suggested questions grounded in a specific document's content."""

    document_id: str
    original_filename: str
    questions: list[str]


class ExportFormat(str, Enum):
    """Supported download export file formats."""

    PDF = "pdf"
    TXT = "txt"


class ExportRequest(BaseModel):
    """Request payload specifying the desired export file format."""

    format: ExportFormat = ExportFormat.PDF
