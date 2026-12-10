"""Shared FastAPI service dependency providers."""

from fastapi import Depends

from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.pdf_service import PDFService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store_service import VectorStoreService


def get_pdf_service() -> PDFService:
    """Provide a PDFService instance."""
    return PDFService()


def get_embedding_service() -> EmbeddingService:
    """Provide an EmbeddingService instance."""
    return EmbeddingService()


def get_vector_store_service(
    embedding_service: EmbeddingService = Depends(get_embedding_service),
) -> VectorStoreService:
    """Provide a VectorStoreService instance."""
    embedding_fn = None
    try:
        embedding_fn = embedding_service.get_embedding_function()
    except Exception:
        embedding_fn = None
    return VectorStoreService(embedding_function=embedding_fn)


def get_llm_service() -> LLMService:
    """Provide an LLMService instance."""
    return LLMService()


def get_retrieval_service(
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
) -> RetrievalService:
    """Provide a RetrievalService reusing the shared VectorStoreService."""
    return RetrievalService(vector_store_service=vector_store_service)
