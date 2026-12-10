"""Reusable persistent ChromaDB vector store service via LangChain."""

import logging
from pathlib import Path
from typing import Any

from langchain_chroma import Chroma
from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from app.core.config import settings

logger = logging.getLogger(__name__)


class VectorStoreError(Exception):
    """Raised when ChromaDB storage or deletion operations fail."""


class _ScoreFilteredRetriever(BaseRetriever):
    """LangChain retriever applying user/doc metadata filters and relevance thresholding."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    vector_store: Chroma
    top_k: int
    where_filter: dict[str, Any]
    score_threshold: float

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        docs_with_distances = self.vector_store.similarity_search_with_score(
            query,
            k=self.top_k,
            filter=self.where_filter,
        )
        if self.score_threshold <= 0.0:
            return [doc for doc, _ in docs_with_distances]

        filtered: list[Document] = []
        for doc, distance in docs_with_distances:
            # Map non-negative distance monotonically to (0, 1] without norm assumptions.
            relevance = 1.0 / (1.0 + max(0.0, float(distance)))
            if relevance >= self.score_threshold:
                filtered.append(doc)
        return filtered


class VectorStoreService:
    """Manages persistent ChromaDB storage with strict user and document isolation."""

    def __init__(
        self,
        persist_directory: Path | None = None,
        collection_name: str | None = None,
        embedding_function: Embeddings | None = None,
    ) -> None:
        self.persist_directory = persist_directory or settings.chroma_dir_path
        self.collection_name = collection_name or settings.CHROMA_COLLECTION_NAME
        self._embedding_function = embedding_function
        self._vector_store: Chroma | None = None

    def get_vector_store(self) -> Chroma:
        """Create or reuse the persistent LangChain Chroma collection."""
        if self._vector_store is None:
            self.persist_directory.mkdir(parents=True, exist_ok=True)
            self._vector_store = Chroma(
                collection_name=self.collection_name,
                persist_directory=str(self.persist_directory),
                embedding_function=self._embedding_function,
            )
        return self._vector_store

    def add_document_chunks(
        self,
        chunks: list[Document],
        embeddings: list[list[float]] | None = None,
    ) -> list[str]:
        """Store chunk text, precomputed embeddings, and metadata in ChromaDB."""
        if not chunks:
            raise VectorStoreError("No chunks provided to store in vector database.")

        ids: list[str] = []
        texts: list[str] = []
        metadatas: list[dict[str, Any]] = []

        for chunk in chunks:
            chunk_id = chunk.metadata.get("chunk_id")
            user_id = chunk.metadata.get("user_id")
            document_id = chunk.metadata.get("document_id")
            if not chunk_id or not user_id or not document_id:
                raise VectorStoreError("Chunk metadata is missing required identifiers.")
            ids.append(str(chunk_id))
            texts.append(chunk.page_content)
            metadatas.append(dict(chunk.metadata))

        store = self.get_vector_store()
        try:
            if embeddings is not None:
                if len(embeddings) != len(chunks):
                    raise VectorStoreError("Embeddings count does not match chunk count.")
                store._collection.upsert(
                    ids=ids,
                    documents=texts,
                    metadatas=metadatas,
                    embeddings=embeddings,
                )
                return ids
            return store.add_documents(documents=chunks, ids=ids)
        except Exception as exc:
            logger.error("ChromaDB write failed (%s).", type(exc).__name__)
            raise VectorStoreError("Failed to store document vectors.") from exc

    def get_document_chunks(self, user_id: str, document_id: str) -> dict[str, Any]:
        """Retrieve chunks belonging exclusively to a specific user and document."""
        store = self.get_vector_store()
        try:
            return store.get(
                where={
                    "$and": [
                        {"user_id": {"$eq": user_id}},
                        {"document_id": {"$eq": document_id}},
                    ]
                }
            )
        except Exception as exc:
            logger.error("ChromaDB query failed (%s).", type(exc).__name__)
            raise VectorStoreError("Failed to query document vectors.") from exc

    def get_user_chunks(self, user_id: str) -> dict[str, Any]:
        """Retrieve all chunks owned by a specific user."""
        store = self.get_vector_store()
        try:
            return store.get(where={"user_id": {"$eq": user_id}})
        except Exception as exc:
            logger.error("ChromaDB query failed (%s).", type(exc).__name__)
            raise VectorStoreError("Failed to query user vectors.") from exc

    def delete_document_chunks(self, user_id: str, document_id: str) -> None:
        """Delete all vector chunks belonging to a user's document."""
        store = self.get_vector_store()
        try:
            store.delete(
                where={
                    "$and": [
                        {"user_id": {"$eq": user_id}},
                        {"document_id": {"$eq": document_id}},
                    ]
                }
            )
        except Exception as exc:
            logger.error("ChromaDB delete failed (%s).", type(exc).__name__)
            raise VectorStoreError("Failed to delete document vectors.") from exc

    def as_retriever(
        self,
        user_id: str,
        document_ids: list[str] | None = None,
        k: int | None = None,
        score_threshold: float | None = None,
    ) -> BaseRetriever:
        """Create a similarity-based LangChain retriever scoped strictly to user_id."""
        if self._embedding_function is None:
            raise VectorStoreError(
                "Embedding function is not configured for vector retrieval."
            )

        top_k = k if k is not None else settings.RETRIEVAL_TOP_K
        threshold = (
            score_threshold
            if score_threshold is not None
            else settings.RETRIEVAL_SCORE_THRESHOLD
        )
        if document_ids:
            doc_filter: dict[str, Any] = (
                {"document_id": {"$eq": document_ids[0]}}
                if len(document_ids) == 1
                else {"document_id": {"$in": document_ids}}
            )
            where_filter: dict[str, Any] = {
                "$and": [{"user_id": {"$eq": user_id}}, doc_filter]
            }
        else:
            where_filter = {"user_id": {"$eq": user_id}}

        store = self.get_vector_store()
        return _ScoreFilteredRetriever(
            vector_store=store,
            top_k=top_k,
            where_filter=where_filter,
            score_threshold=threshold,
        )
