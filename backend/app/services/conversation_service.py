"""Conversation and message persistence service with strict user ownership."""

from datetime import datetime, timezone

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import settings
from app.models.conversation import ConversationInDB
from app.models.message import CitationRecord, MessageInDB, MessageRole
from app.schemas.chat import (
    CitationSchema,
    ConversationDetailResponse,
    ConversationSummary,
    MessageResponse,
)

CONVERSATIONS_COLLECTION = "conversations"
MESSAGES_COLLECTION = "messages"


class ConversationNotFoundError(Exception):
    """Raised when a requested conversation does not exist."""


class ConversationAccessDeniedError(Exception):
    """Raised when a user tries to access or delete another user's conversation."""


def _to_conversation_summary(conv: ConversationInDB) -> ConversationSummary:
    """Map ConversationInDB to public ConversationSummary."""
    return ConversationSummary(
        id=conv.id,
        user_id=conv.user_id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _to_message_response(msg: MessageInDB) -> MessageResponse:
    """Map MessageInDB to public MessageResponse."""
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        citations=[
            CitationSchema(
                document_id=c.document_id,
                source=c.source,
                page=c.page,
                chunk_id=c.chunk_id,
                snippet=c.snippet,
            )
            for c in msg.citations
        ],
        created_at=msg.created_at,
    )


def build_conversation_title(question: str, max_length: int = 80) -> str:
    """Build a readable conversation title from the initial question."""
    cleaned = " ".join(question.split())
    if len(cleaned) <= max_length:
        return cleaned
    return f"{cleaned[: max_length - 3].rstrip()}..."


async def create_conversation(
    db: AsyncDatabase,
    user_id: str,
    title: str,
) -> ConversationSummary:
    """Create a new conversation owned by user_id."""
    now = datetime.now(timezone.utc)
    conv_id = ObjectId()
    doc = {
        "_id": conv_id,
        "user_id": user_id,
        "title": title.strip() or "New Conversation",
        "created_at": now,
        "updated_at": now,
    }
    await db[CONVERSATIONS_COLLECTION].insert_one(doc)
    return _to_conversation_summary(ConversationInDB.from_mongo(doc))


async def get_owned_conversation(
    db: AsyncDatabase,
    user_id: str,
    conversation_id: str,
) -> ConversationSummary:
    """Fetch a conversation by ID and verify ownership."""
    if not ObjectId.is_valid(conversation_id):
        raise ConversationNotFoundError("Conversation not found.")

    doc = await db[CONVERSATIONS_COLLECTION].find_one(
        {"_id": ObjectId(conversation_id)}
    )
    if doc is None:
        raise ConversationNotFoundError("Conversation not found.")

    if str(doc.get("user_id")) != user_id:
        raise ConversationAccessDeniedError(
            "You do not have permission to access this conversation."
        )

    return _to_conversation_summary(ConversationInDB.from_mongo(doc))


async def list_user_conversations(
    db: AsyncDatabase,
    user_id: str,
) -> list[ConversationSummary]:
    """List all conversations belonging to user_id ordered by most recently updated."""
    cursor = db[CONVERSATIONS_COLLECTION].find({"user_id": user_id}).sort(
        "updated_at", -1
    )
    docs = await cursor.to_list(length=None)
    return [
        _to_conversation_summary(ConversationInDB.from_mongo(doc)) for doc in docs
    ]


async def get_recent_messages(
    db: AsyncDatabase,
    user_id: str,
    conversation_id: str,
    limit: int | None = None,
) -> list[MessageResponse]:
    """Load up to `limit` most recent messages for an owned conversation."""
    await get_owned_conversation(db, user_id, conversation_id)

    max_messages = limit if limit is not None else settings.MAX_HISTORY_MESSAGES
    if max_messages <= 0:
        return []

    cursor = (
        db[MESSAGES_COLLECTION]
        .find({"conversation_id": conversation_id, "user_id": user_id})
        .sort("created_at", -1)
        .limit(max_messages)
    )
    recent_desc = await cursor.to_list(length=max_messages)
    recent_asc = list(reversed(recent_desc))
    return [_to_message_response(MessageInDB.from_mongo(doc)) for doc in recent_asc]


async def get_conversation_detail(
    db: AsyncDatabase,
    user_id: str,
    conversation_id: str,
) -> ConversationDetailResponse:
    """Return an owned conversation along with all of its messages in order."""
    conversation = await get_owned_conversation(db, user_id, conversation_id)
    cursor = (
        db[MESSAGES_COLLECTION]
        .find({"conversation_id": conversation_id, "user_id": user_id})
        .sort("created_at", 1)
    )
    docs = await cursor.to_list(length=None)
    messages = [_to_message_response(MessageInDB.from_mongo(doc)) for doc in docs]
    return ConversationDetailResponse(conversation=conversation, messages=messages)


async def add_message(
    db: AsyncDatabase,
    *,
    user_id: str,
    conversation_id: str,
    role: MessageRole,
    content: str,
    citations: list[CitationSchema] | None = None,
) -> MessageResponse:
    """Persist a user or assistant message and update conversation timestamp."""
    now = datetime.now(timezone.utc)
    msg_id = ObjectId()
    citation_dicts = [
        CitationRecord(
            document_id=c.document_id,
            source=c.source,
            page=c.page,
            chunk_id=c.chunk_id,
            snippet=c.snippet,
        ).model_dump()
        for c in (citations or [])
    ]
    doc = {
        "_id": msg_id,
        "conversation_id": conversation_id,
        "user_id": user_id,
        "role": role.value,
        "content": content,
        "citations": citation_dicts,
        "created_at": now,
    }
    await db[MESSAGES_COLLECTION].insert_one(doc)
    await db[CONVERSATIONS_COLLECTION].update_one(
        {"_id": ObjectId(conversation_id), "user_id": user_id},
        {"$set": {"updated_at": now}},
    )
    return _to_message_response(MessageInDB.from_mongo(doc))


async def delete_conversation(
    db: AsyncDatabase,
    user_id: str,
    conversation_id: str,
) -> str:
    """Delete an owned conversation and all of its messages."""
    await get_owned_conversation(db, user_id, conversation_id)
    await db[MESSAGES_COLLECTION].delete_many(
        {"conversation_id": conversation_id, "user_id": user_id}
    )
    await db[CONVERSATIONS_COLLECTION].delete_one(
        {"_id": ObjectId(conversation_id), "user_id": user_id}
    )
    return conversation_id
