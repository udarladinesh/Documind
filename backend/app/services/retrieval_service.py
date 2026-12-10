"""ChromaDB retrieval service with document ownership validation."""

import asyncio
import logging

from bson import ObjectId
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import settings
from app.models.document import DocumentStatus
from app.services.vector_store_service import VectorStoreError, VectorStoreService

logger = logging.getLogger(__name__)

DOCUMENTS_COLLECTION = "documents"


class RetrievalError(Exception):
    """Raised when vector similarity retrieval fails."""


class DocumentSelectionNotFoundError(Exception):
    """Raised when one or more requested document IDs do not exist."""


class DocumentSelectionForbiddenError(Exception):
    """Raised when a user tries to query another user's documents."""


class DocumentSelectionUnreadyError(Exception):
    """Raised when one or more selected documents have not completed processing."""


class _MultiDocumentRetriever(BaseRetriever):
    """LangChain retriever that fetches balanced chunks across multiple documents."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    retrievers: list[BaseRetriever]
    max_total: int

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        per_doc_results = [retriever.invoke(query) for retriever in self.retrievers]
        merged: list[Document] = []
        seen_ids: set[str] = set()

        # Round-robin across documents so every selected document is represented.
        max_len = max((len(docs) for docs in per_doc_results), default=0)
        for idx in range(max_len):
            for docs in per_doc_results:
                if idx >= len(docs):
                    continue
                doc = docs[idx]
                chunk_key = str(doc.metadata.get("chunk_id") or id(doc))
                if chunk_key in seen_ids:
                    continue
                seen_ids.add(chunk_key)
                merged.append(doc)
                if len(merged) >= self.max_total:
                    return merged
        return merged


class RetrievalService:
    """Retrieves relevant document chunks from ChromaDB scoped to the user."""

    def __init__(self, vector_store_service: VectorStoreService) -> None:
        self.vector_store_service = vector_store_service

    async def validate_document_ids(
        self,
        db: AsyncDatabase,
        user_id: str,
        document_ids: list[str] | None,
    ) -> list[str] | None:
        """Verify that every requested document_id exists and belongs to user_id."""
        if not document_ids:
            return None

        object_ids: list[ObjectId] = []
        for doc_id in document_ids:
            if not ObjectId.is_valid(doc_id):
                raise DocumentSelectionNotFoundError(
                    "One or more requested documents were not found."
                )
            object_ids.append(ObjectId(doc_id))

        cursor = db[DOCUMENTS_COLLECTION].find({"_id": {"$in": object_ids}})
        found_docs = await cursor.to_list(length=len(object_ids))

        if len(found_docs) != len(object_ids):
            raise DocumentSelectionNotFoundError(
                "One or more requested documents were not found."
            )

        for doc in found_docs:
            if str(doc.get("user_id")) != user_id:
                raise DocumentSelectionForbiddenError(
                    "You do not have permission to query one or more requested documents."
                )
            if "status" in doc and doc.get("status") != DocumentStatus.COMPLETED.value:
                raise DocumentSelectionUnreadyError(
                    "One or more selected documents have not finished processing."
                )

        return document_ids

    def get_retriever(
        self,
        user_id: str,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> BaseRetriever:
        """Build a user-scoped similarity retriever (balanced across multiple docs)."""
        k = top_k if top_k is not None else settings.RETRIEVAL_TOP_K
        try:
            if document_ids and len(document_ids) > 1:
                per_doc_k = max(2, (k + len(document_ids) - 1) // len(document_ids))
                per_doc_retrievers = [
                    self.vector_store_service.as_retriever(
                        user_id=user_id,
                        document_ids=[doc_id],
                        k=per_doc_k,
                        score_threshold=score_threshold,
                    )
                    for doc_id in document_ids
                ]
                return _MultiDocumentRetriever(
                    retrievers=per_doc_retrievers,
                    max_total=max(k, len(document_ids) * 2),
                )

            return self.vector_store_service.as_retriever(
                user_id=user_id,
                document_ids=document_ids,
                k=k,
                score_threshold=score_threshold,
            )
        except VectorStoreError as exc:
            raise RetrievalError(str(exc)) from exc

    async def retrieve_chunks(
        self,
        user_id: str,
        query: str,
        document_ids: list[str] | None = None,
        top_k: int | None = None,
        score_threshold: float | None = None,
    ) -> list[Document]:
        """Retrieve relevant chunks for a query scoped strictly to user_id."""
        retriever = self.get_retriever(
            user_id=user_id,
            document_ids=document_ids,
            top_k=top_k,
            score_threshold=score_threshold,
        )
        try:
            return await asyncio.to_thread(retriever.invoke, query)
        except Exception as exc:
            logger.error("Vector retrieval failed (%s).", type(exc).__name__)
            raise RetrievalError(
                "Failed to retrieve relevant document sections."
            ) from exc
