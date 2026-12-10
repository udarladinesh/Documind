"""Orchestrates the end-to-end PDF processing pipeline and document metadata CRUD."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from bson import ObjectId
from fastapi import UploadFile, status
from pymongo.asynchronous.database import AsyncDatabase

from app.models.document import DocumentInDB, DocumentStatus
from app.schemas.document import DocumentResponse
from app.services.embedding_service import EmbeddingService, EmbeddingServiceError
from app.services.pdf_service import (
    PDFProcessingError,
    PDFService,
    PDFTooLargeError,
    PDFValidationError,
)
from app.services.vector_store_service import VectorStoreError, VectorStoreService

logger = logging.getLogger(__name__)

DOCUMENTS_COLLECTION = "documents"


class DocumentNotFoundError(Exception):
    """Raised when a requested document does not exist."""


class DocumentAccessDeniedError(Exception):
    """Raised when a user attempts to access or delete another user's document."""


class DocumentPipelineError(Exception):
    """Raised when document processing fails after upload validation."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def to_document_response(doc: DocumentInDB) -> DocumentResponse:
    """Convert internal DocumentInDB model to a public DocumentResponse."""
    return DocumentResponse(
        id=doc.id,
        user_id=doc.user_id,
        original_filename=doc.original_filename,
        stored_filename=doc.stored_filename,
        file_size=doc.file_size,
        status=doc.status,
        total_pages=doc.total_pages,
        total_chunks=doc.total_chunks,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


async def _get_owned_document_raw(
    db: AsyncDatabase,
    user_id: str,
    document_id: str,
) -> Mapping[str, Any]:
    """Fetch a document by ID and enforce ownership."""
    if not ObjectId.is_valid(document_id):
        raise DocumentNotFoundError("Document not found.")

    doc = await db[DOCUMENTS_COLLECTION].find_one({"_id": ObjectId(document_id)})
    if doc is None:
        raise DocumentNotFoundError("Document not found.")

    if str(doc.get("user_id")) != user_id:
        raise DocumentAccessDeniedError(
            "You do not have permission to access this document."
        )

    return doc


async def process_and_store_document(
    db: AsyncDatabase,
    user_id: str,
    file: UploadFile,
    pdf_service: PDFService,
    embedding_service: EmbeddingService,
    vector_store_service: VectorStoreService,
) -> DocumentResponse:
    """Run the complete PDF ingestion pipeline and store metadata and vectors."""
    try:
        original_filename, content = await pdf_service.read_and_validate_upload(file)
    except PDFTooLargeError as exc:
        raise DocumentPipelineError(str(exc), status.HTTP_413_CONTENT_TOO_LARGE) from exc
    except PDFValidationError as exc:
        raise DocumentPipelineError(str(exc), status.HTTP_400_BAD_REQUEST) from exc

    doc_object_id = ObjectId()
    document_id = str(doc_object_id)
    stored_filename = f"{document_id}.pdf"
    now = datetime.now(timezone.utc)

    initial_record = {
        "_id": doc_object_id,
        "user_id": user_id,
        "original_filename": original_filename,
        "stored_filename": stored_filename,
        "file_size": len(content),
        "status": DocumentStatus.PROCESSING.value,
        "total_pages": 0,
        "total_chunks": 0,
        "created_at": now,
        "updated_at": now,
    }
    await db[DOCUMENTS_COLLECTION].insert_one(initial_record)

    saved_file = False
    vectors_written = False
    try:
        saved_path = await asyncio.to_thread(
            pdf_service.save_pdf,
            content,
            stored_filename,
        )
        saved_file = True

        pages, total_pages = await asyncio.to_thread(
            pdf_service.extract_pages,
            saved_path,
            original_filename,
        )

        chunks = pdf_service.split_pages(
            pages,
            document_id=document_id,
            user_id=user_id,
            original_filename=original_filename,
        )

        chunk_texts = [chunk.page_content for chunk in chunks]
        embeddings = await embedding_service.aembed_texts(chunk_texts)

        await asyncio.to_thread(
            vector_store_service.add_document_chunks,
            chunks,
            embeddings,
        )
        vectors_written = True

        completed_at = datetime.now(timezone.utc)
        await db[DOCUMENTS_COLLECTION].update_one(
            {"_id": doc_object_id, "user_id": user_id},
            {
                "$set": {
                    "status": DocumentStatus.COMPLETED.value,
                    "total_pages": total_pages,
                    "total_chunks": len(chunks),
                    "updated_at": completed_at,
                }
            },
        )

        completed_record = {
            **initial_record,
            "status": DocumentStatus.COMPLETED.value,
            "total_pages": total_pages,
            "total_chunks": len(chunks),
            "updated_at": completed_at,
        }
        return to_document_response(DocumentInDB.from_mongo(completed_record))

    except (PDFProcessingError, EmbeddingServiceError, VectorStoreError, Exception) as exc:
        logger.error(
            "Document processing failed for document_id=%s (%s).",
            document_id,
            type(exc).__name__,
        )

        if vectors_written:
            try:
                await asyncio.to_thread(
                    vector_store_service.delete_document_chunks,
                    user_id,
                    document_id,
                )
            except Exception:
                logger.warning(
                    "Failed to clean up ChromaDB vectors for document_id=%s.",
                    document_id,
                )

        if saved_file:
            try:
                await asyncio.to_thread(pdf_service.delete_stored_file, stored_filename)
            except Exception:
                logger.warning(
                    "Failed to clean up stored file for document_id=%s.",
                    document_id,
                )

        try:
            await db[DOCUMENTS_COLLECTION].update_one(
                {"_id": doc_object_id, "user_id": user_id},
                {
                    "$set": {
                        "status": DocumentStatus.FAILED.value,
                        "updated_at": datetime.now(timezone.utc),
                    }
                },
            )
        except Exception:
            logger.warning(
                "Failed to update FAILED status for document_id=%s.",
                document_id,
            )

        if isinstance(exc, PDFProcessingError):
            raise DocumentPipelineError(
                str(exc),
                status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc
        if isinstance(exc, EmbeddingServiceError):
            raise DocumentPipelineError(
                "Failed to generate embeddings for the uploaded document.",
                status.HTTP_502_BAD_GATEWAY,
            ) from exc
        raise DocumentPipelineError(
            "An error occurred while processing the uploaded PDF.",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc


async def list_user_documents(
    db: AsyncDatabase,
    user_id: str,
) -> list[DocumentResponse]:
    """List all documents belonging to the authenticated user."""
    cursor = db[DOCUMENTS_COLLECTION].find({"user_id": user_id}).sort("created_at", -1)
    documents = await cursor.to_list(length=None)
    return [to_document_response(DocumentInDB.from_mongo(doc)) for doc in documents]


async def get_user_document(
    db: AsyncDatabase,
    user_id: str,
    document_id: str,
) -> DocumentResponse:
    """Retrieve metadata for a single document owned by the authenticated user."""
    doc = await _get_owned_document_raw(db, user_id, document_id)
    return to_document_response(DocumentInDB.from_mongo(doc))


async def get_user_document_file(
    db: AsyncDatabase,
    user_id: str,
    document_id: str,
    pdf_service: PDFService,
) -> tuple[Path, str]:
    """Return the stored PDF path and original filename for an owned document."""
    doc = await _get_owned_document_raw(db, user_id, document_id)
    if doc.get("status") != DocumentStatus.COMPLETED.value:
        raise DocumentNotFoundError("Document file is not available for preview.")
    file_path = pdf_service.resolve_safe_path(str(doc["stored_filename"]))
    if not file_path.exists() or not file_path.is_file():
        raise DocumentNotFoundError("Stored PDF file not found.")
    return file_path, str(doc["original_filename"])


async def delete_user_document(
    db: AsyncDatabase,
    user_id: str,
    document_id: str,
    pdf_service: PDFService,
    vector_store_service: VectorStoreService,
) -> str:
    """Delete a user's document metadata, stored PDF file, and ChromaDB chunks."""
    doc = await _get_owned_document_raw(db, user_id, document_id)

    await asyncio.to_thread(
        vector_store_service.delete_document_chunks,
        user_id,
        document_id,
    )
    await asyncio.to_thread(pdf_service.delete_stored_file, doc["stored_filename"])
    await db[DOCUMENTS_COLLECTION].delete_one(
        {"_id": ObjectId(document_id), "user_id": user_id}
    )
    await db["document_summaries"].delete_one(
        {"document_id": document_id, "user_id": user_id}
    )
    return document_id
