"""Pydantic response schemas for document management endpoints."""

from datetime import datetime

from pydantic import BaseModel

from app.models.document import DocumentStatus


class DocumentResponse(BaseModel):
    """Public document metadata representation."""

    id: str
    user_id: str
    original_filename: str
    stored_filename: str
    file_size: int
    status: DocumentStatus
    total_pages: int
    total_chunks: int
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    """Response returned after uploading and processing a PDF document."""

    message: str
    document: DocumentResponse


class DocumentListResponse(BaseModel):
    """Response returned when listing a user's uploaded documents."""

    documents: list[DocumentResponse]
    total: int


class DocumentDeleteResponse(BaseModel):
    """Response returned after deleting a document and its vector chunks."""

    message: str
    document_id: str
