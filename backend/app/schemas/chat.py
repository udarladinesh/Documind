"""Pydantic request and response schemas for RAG chat and conversation history."""

from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.message import MessageRole


class CitationSchema(BaseModel):
    """Structured source citation derived from retrieved document chunks."""

    document_id: str
    source: str
    page: int
    chunk_id: str
    snippet: str


class AskQuestionRequest(BaseModel):
    """Request payload for asking a question against uploaded documents."""

    question: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None
    document_ids: list[str] | None = None

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        """Strip whitespace and ensure the question is not empty."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be empty.")
        return cleaned

    @field_validator("conversation_id")
    @classmethod
    def clean_conversation_id(cls, value: str | None) -> str | None:
        """Normalize optional conversation ID."""
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("document_ids")
    @classmethod
    def clean_document_ids(cls, value: list[str] | None) -> list[str] | None:
        """Trim and deduplicate optional document IDs while preserving order."""
        if value is None:
            return None
        deduped: list[str] = []
        seen: set[str] = set()
        for item in value:
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                deduped.append(cleaned)
        return deduped or None


class AskQuestionResponse(BaseModel):
    """Response returned from POST /api/chat/ask."""

    conversation_id: str
    question: str
    answer: str
    citations: list[CitationSchema]


class ConversationSummary(BaseModel):
    """Public metadata for a chat conversation."""

    id: str
    user_id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    """List of conversations owned by the authenticated user."""

    conversations: list[ConversationSummary]
    total: int


class MessageResponse(BaseModel):
    """Public representation of a conversation message."""

    id: str
    conversation_id: str
    role: MessageRole
    content: str
    citations: list[CitationSchema]
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    """Full conversation metadata and ordered message history."""

    conversation: ConversationSummary
    messages: list[MessageResponse]


class ConversationDeleteResponse(BaseModel):
    """Confirmation returned after deleting a conversation and its messages."""

    message: str
    conversation_id: str
