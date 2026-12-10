"""Reusable Google Gemini embedding service via LangChain."""

import asyncio
import logging

from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.config import settings

logger = logging.getLogger(__name__)


class EmbeddingServiceError(Exception):
    """Raised when Gemini embedding configuration or API generation fails."""


class EmbeddingService:
    """Generates vector embeddings for document chunks using Google Gemini."""

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
    ) -> None:
        self._api_key = api_key if api_key is not None else settings.GOOGLE_API_KEY
        self._model_name = (
            model_name if model_name is not None else settings.GEMINI_EMBEDDING_MODEL
        )
        self._embeddings_client: GoogleGenerativeAIEmbeddings | None = None

    def get_embedding_function(self) -> GoogleGenerativeAIEmbeddings:
        """Return a configured GoogleGenerativeAIEmbeddings instance."""
        key = self._api_key.strip()
        if not key:
            raise EmbeddingServiceError("Embedding service is not configured.")

        if self._embeddings_client is None:
            self._embeddings_client = GoogleGenerativeAIEmbeddings(
                model=self._model_name,
                api_key=key,
            )
        return self._embeddings_client

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for non-empty text chunks."""
        if not texts:
            raise EmbeddingServiceError("No text chunks provided for embedding.")

        cleaned_texts = [text.strip() for text in texts]
        if any(not text for text in cleaned_texts):
            raise EmbeddingServiceError("Cannot generate embeddings for empty chunks.")

        client = self.get_embedding_function()
        try:
            vectors = client.embed_documents(cleaned_texts)
        except Exception as exc:
            logger.error("Gemini embedding generation failed (%s).", type(exc).__name__)
            raise EmbeddingServiceError(
                "Failed to generate embeddings for the document."
            ) from exc

        if len(vectors) != len(cleaned_texts):
            raise EmbeddingServiceError(
                "Embedding count mismatch returned by the embedding provider."
            )
        return vectors

    async def aembed_texts(self, texts: list[str]) -> list[list[float]]:
        """Asynchronously generate embeddings without blocking the event loop."""
        return await asyncio.to_thread(self.embed_texts, texts)
