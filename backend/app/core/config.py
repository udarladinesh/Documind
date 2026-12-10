"""Application configuration loaded from environment variables."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Application settings sourced from environment variables and backend/.env."""

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application settings (Phase 1)
    APP_NAME: str = "DocuMind API"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    HOST: str = "127.0.0.1"
    PORT: int = 8000

    # CORS settings
    FRONTEND_ORIGIN: str = "http://localhost:5173"
    CORS_ORIGINS_RAW: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="CORS_ORIGINS",
    )

    # MongoDB Atlas settings (Phase 2)
    MONGODB_URI: str = ""
    MONGODB_DATABASE: str = "documind"

    # JWT authentication settings (Phase 2)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Google Gemini Embeddings & Chat (Phases 3 & 4)
    GOOGLE_API_KEY: str = ""
    GEMINI_EMBEDDING_MODEL: str = "models/gemini-embedding-001"
    GEMINI_CHAT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_FALLBACK_MODELS_RAW: str = Field(
        default="gemini-3.5-flash,gemini-3.7-flash,gemini-3.8-flash",
        validation_alias="GEMINI_FALLBACK_MODELS",
    )
    GEMINI_TEMPERATURE: float = 0.2
    LLM_REQUEST_TIMEOUT_SECONDS: float = 60.0

    # RAG & Conversation Settings (Phase 4)
    RETRIEVAL_TOP_K: int = 4
    RETRIEVAL_SCORE_THRESHOLD: float = 0.45
    MAX_HISTORY_MESSAGES: int = 6

    # Advanced Document Intelligence Settings (Phase 5)
    SUMMARY_GROUP_CHAR_LIMIT: int = 8000
    COMPARE_MAX_DOCUMENTS: int = 5
    COMPARE_CHUNKS_PER_DOC: int = 4
    DEFAULT_SUGGESTED_QUESTIONS: int = 5

    # ChromaDB & PDF Storage (Phase 3)
    CHROMA_PERSIST_DIRECTORY: str = "./chroma_db"
    CHROMA_COLLECTION_NAME: str = "documind_documents"
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 20

    # Text Chunking (Phase 3)
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200

    @property
    def CORS_ORIGINS(self) -> list[str]:
        """Return deduplicated list of allowed CORS origins."""
        origins = [
            origin.strip()
            for origin in self.CORS_ORIGINS_RAW.split(",")
            if origin.strip()
        ]
        frontend_origin = self.FRONTEND_ORIGIN.strip()
        if frontend_origin and frontend_origin not in origins:
            origins.append(frontend_origin)
        return origins

    @property
    def GEMINI_FALLBACK_MODELS(self) -> list[str]:
        """Return ordered fallback Gemini chat model names excluding primary."""
        primary = self.GEMINI_CHAT_MODEL.strip()
        models: list[str] = []
        for name in self.GEMINI_FALLBACK_MODELS_RAW.split(","):
            cleaned = name.strip()
            if cleaned and cleaned != primary and cleaned not in models:
                models.append(cleaned)
        return models

    @property
    def upload_dir_path(self) -> Path:
        """Resolve upload directory path relative to backend/ if not absolute."""
        path = Path(self.UPLOAD_DIR)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def chroma_dir_path(self) -> Path:
        """Resolve ChromaDB persist directory relative to backend/ if not absolute."""
        path = Path(self.CHROMA_PERSIST_DIRECTORY)
        return path if path.is_absolute() else BASE_DIR / path

    @property
    def max_upload_size_bytes(self) -> int:
        """Return maximum allowed upload size in bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


settings = Settings()
