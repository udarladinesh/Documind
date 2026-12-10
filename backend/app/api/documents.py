"""Document upload, management, summarization, comparison, suggestions, and export routes."""

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError
from starlette.background import BackgroundTask

from app.api.auth import get_current_user
from app.api.deps import (
    get_embedding_service,
    get_llm_service,
    get_pdf_service,
    get_retrieval_service,
    get_vector_store_service,
)
from app.core.config import settings
from app.database import get_database
from app.schemas.auth import UserResponse
from app.schemas.document import (
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentUploadResponse,
)
from app.schemas.intelligence import (
    CompareDocumentsRequest,
    CompareDocumentsResponse,
    DocumentSummaryResponse,
    ExportRequest,
    SuggestedQuestionsResponse,
    SummarizeDocumentRequest,
)
from app.services.comparison_service import ComparisonError, compare_documents
from app.services.document_processing_service import (
    DocumentAccessDeniedError,
    DocumentNotFoundError,
    DocumentPipelineError,
    delete_user_document,
    get_user_document,
    get_user_document_file,
    list_user_documents,
    process_and_store_document,
)
from app.services.embedding_service import EmbeddingService
from app.services.export_service import cleanup_temp_file, export_document_summary
from app.services.llm_service import LLMService, LLMServiceError
from app.services.pdf_service import PDFService
from app.services.retrieval_service import (
    DocumentSelectionForbiddenError,
    DocumentSelectionNotFoundError,
    DocumentSelectionUnreadyError,
    RetrievalError,
    RetrievalService,
)
from app.services.suggestion_service import SuggestionError, generate_suggested_questions
from app.services.summarization_service import (
    SummarizationError,
    SummaryNotFoundError,
    get_cached_summary,
    summarize_document,
)
from app.services.vector_store_service import VectorStoreError, VectorStoreService

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    pdf_service: PDFService = Depends(get_pdf_service),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
) -> DocumentUploadResponse:
    """Upload a PDF document, extract and chunk text, embed it, and store in ChromaDB."""
    try:
        document = await process_and_store_document(
            db=db,
            user_id=current_user.id,
            file=file,
            pdf_service=pdf_service,
            embedding_service=embedding_service,
            vector_store_service=vector_store_service,
        )
    except DocumentPipelineError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return DocumentUploadResponse(
        message="Document uploaded and processed successfully.",
        document=document,
    )


@router.get("", response_model=DocumentListResponse, status_code=status.HTTP_200_OK)
async def list_documents(
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> DocumentListResponse:
    """List all documents uploaded by the authenticated user."""
    try:
        documents = await list_user_documents(db=db, user_id=current_user.id)
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return DocumentListResponse(documents=documents, total=len(documents))


@router.post(
    "/compare",
    response_model=CompareDocumentsResponse,
    status_code=status.HTTP_200_OK,
)
async def compare_user_documents(
    payload: CompareDocumentsRequest,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> CompareDocumentsResponse:
    """Compare two or more owned documents and return cited similarities and differences."""
    try:
        return await compare_documents(
            db=db,
            user_id=current_user.id,
            document_ids=payload.document_ids,
            focus_topic=payload.focus_topic,
            retrieval_service=retrieval_service,
            llm_service=llm_service,
        )
    except DocumentSelectionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentSelectionForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except (ComparisonError, DocumentSelectionUnreadyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except RetrievalError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        )
    except LLMServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> DocumentResponse:
    """Return metadata for a specific document owned by the authenticated user."""
    try:
        return await get_user_document(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.get(
    "/{document_id}/file",
    status_code=status.HTTP_200_OK,
)
async def get_document_file(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    pdf_service: PDFService = Depends(get_pdf_service),
) -> FileResponse:
    """Stream the stored PDF file for an owned document."""
    try:
        file_path, original_filename = await get_user_document_file(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            pdf_service=pdf_service,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return FileResponse(
        path=file_path,
        media_type="application/pdf",
        filename=original_filename,
        content_disposition_type="inline",
    )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    status_code=status.HTTP_200_OK,
)
async def delete_document(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    pdf_service: PDFService = Depends(get_pdf_service),
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
) -> DocumentDeleteResponse:
    """Delete a user's document metadata, stored PDF file, and ChromaDB chunks."""
    try:
        deleted_id = await delete_user_document(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            pdf_service=pdf_service,
            vector_store_service=vector_store_service,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except VectorStoreError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete document vectors.",
        )
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return DocumentDeleteResponse(
        message="Document deleted successfully.",
        document_id=deleted_id,
    )


@router.post(
    "/{document_id}/summarize",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def summarize_user_document(
    document_id: str,
    payload: SummarizeDocumentRequest = Body(default_factory=SummarizeDocumentRequest),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    pdf_service: PDFService = Depends(get_pdf_service),
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> DocumentSummaryResponse:
    """Generate or retrieve a cached structured summary for an owned document."""
    try:
        return await summarize_document(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            pdf_service=pdf_service,
            vector_store_service=vector_store_service,
            llm_service=llm_service,
            force_refresh=payload.force_refresh,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except SummarizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except LLMServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.get(
    "/{document_id}/summary",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document_summary(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> DocumentSummaryResponse:
    """Return the cached summary for an owned document."""
    try:
        return await get_cached_summary(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
        )
    except (DocumentNotFoundError, SummaryNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.get(
    "/{document_id}/suggested-questions",
    response_model=SuggestedQuestionsResponse,
    status_code=status.HTTP_200_OK,
)
async def get_suggested_questions(
    document_id: str,
    limit: int = Query(
        default=settings.DEFAULT_SUGGESTED_QUESTIONS,
        ge=1,
        le=10,
    ),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> SuggestedQuestionsResponse:
    """Generate content-grounded question suggestions for an owned document."""
    try:
        return await generate_suggested_questions(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            vector_store_service=vector_store_service,
            llm_service=llm_service,
            limit=limit,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except SuggestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    except LLMServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.post(
    "/{document_id}/export-summary",
    status_code=status.HTTP_200_OK,
)
async def export_summary_file(
    document_id: str,
    payload: ExportRequest = Body(default_factory=ExportRequest),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> FileResponse:
    """Export an owned document's cached summary as PDF or plain text."""
    try:
        exported = await export_document_summary(
            db=db,
            user_id=current_user.id,
            document_id=document_id,
            export_format=payload.format,
        )
    except (DocumentNotFoundError, SummaryNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return FileResponse(
        path=exported.file_path,
        media_type=exported.media_type,
        filename=exported.filename,
        background=BackgroundTask(cleanup_temp_file, exported.file_path),
    )
