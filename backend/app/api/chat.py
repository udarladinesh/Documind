"""RAG question-answering, conversation history, and export API routes."""

from fastapi import APIRouter, Body, Depends, HTTPException, status
from fastapi.responses import FileResponse
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError
from starlette.background import BackgroundTask

from app.api.auth import get_current_user
from app.api.deps import get_llm_service, get_retrieval_service
from app.database import get_database
from app.schemas.auth import UserResponse
from app.schemas.chat import (
    AskQuestionRequest,
    AskQuestionResponse,
    ConversationDeleteResponse,
    ConversationDetailResponse,
    ConversationListResponse,
)
from app.schemas.intelligence import ExportRequest
from app.services.conversation_service import (
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    delete_conversation,
    get_conversation_detail,
    list_user_conversations,
)
from app.services.export_service import cleanup_temp_file, export_conversation
from app.services.llm_service import LLMService, LLMServiceError
from app.services.rag_service import RAGService
from app.services.retrieval_service import (
    DocumentSelectionForbiddenError,
    DocumentSelectionNotFoundError,
    DocumentSelectionUnreadyError,
    RetrievalError,
    RetrievalService,
)

router = APIRouter(prefix="/chat", tags=["Chat"])


def get_rag_service(
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
    llm_service: LLMService = Depends(get_llm_service),
) -> RAGService:
    """Provide a RAGService instance."""
    return RAGService(
        retrieval_service=retrieval_service,
        llm_service=llm_service,
    )


@router.post("/ask", response_model=AskQuestionResponse, status_code=status.HTTP_200_OK)
async def ask_question(
    payload: AskQuestionRequest,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
    rag_service: RAGService = Depends(get_rag_service),
) -> AskQuestionResponse:
    """Answer a question grounded in the authenticated user's uploaded PDFs."""
    try:
        return await rag_service.ask_question(
            db=db,
            user_id=current_user.id,
            question=payload.question,
            conversation_id=payload.conversation_id,
            document_ids=payload.document_ids,
        )
    except (DocumentSelectionNotFoundError, ConversationNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (DocumentSelectionForbiddenError, ConversationAccessDeniedError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except DocumentSelectionUnreadyError as exc:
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
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        )
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_conversations(
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ConversationListResponse:
    """List all conversations belonging to the authenticated user."""
    try:
        conversations = await list_user_conversations(db=db, user_id=current_user.id)
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return ConversationListResponse(
        conversations=conversations,
        total=len(conversations),
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_conversation(
    conversation_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ConversationDetailResponse:
    """Return an owned conversation and its persisted messages with citations."""
    try:
        return await get_conversation_detail(
            db=db,
            user_id=current_user.id,
            conversation_id=conversation_id,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )


@router.delete(
    "/conversations/{conversation_id}",
    response_model=ConversationDeleteResponse,
    status_code=status.HTTP_200_OK,
)
async def remove_conversation(
    conversation_id: str,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> ConversationDeleteResponse:
    """Delete an owned conversation and all associated messages."""
    try:
        deleted_id = await delete_conversation(
            db=db,
            user_id=current_user.id,
            conversation_id=conversation_id,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )

    return ConversationDeleteResponse(
        message="Conversation deleted successfully.",
        conversation_id=deleted_id,
    )


@router.post(
    "/conversations/{conversation_id}/export",
    status_code=status.HTTP_200_OK,
)
async def export_conversation_file(
    conversation_id: str,
    payload: ExportRequest = Body(default_factory=ExportRequest),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncDatabase = Depends(get_database),
) -> FileResponse:
    """Export an owned conversation's Q&A history and citations as PDF or plain text."""
    try:
        exported = await export_conversation(
            db=db,
            user_id=current_user.id,
            conversation_id=conversation_id,
            export_format=payload.format,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ConversationAccessDeniedError as exc:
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
