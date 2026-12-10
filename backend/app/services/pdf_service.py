"""PDF validation, text extraction (PyPDFLoader), and chunking service."""

import re
from pathlib import Path

from fastapi import UploadFile
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "application/x-pdf",
    "application/octet-stream",
}


class PDFValidationError(Exception):
    """Raised when an uploaded file fails extension, size, or format checks."""


class PDFTooLargeError(PDFValidationError):
    """Raised when an uploaded PDF exceeds the configured maximum size."""


class PDFProcessingError(Exception):
    """Raised when a PDF cannot be parsed or contains no extractable text."""


class PDFService:
    """Handles PDF file validation, storage, page extraction, and text splitting."""

    def __init__(
        self,
        upload_dir: Path | None = None,
        max_upload_size_bytes: int | None = None,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> None:
        self.upload_dir = upload_dir or settings.upload_dir_path
        self.max_upload_size_bytes = (
            max_upload_size_bytes
            if max_upload_size_bytes is not None
            else settings.max_upload_size_bytes
        )
        self.chunk_size = chunk_size if chunk_size is not None else settings.CHUNK_SIZE
        self.chunk_overlap = (
            chunk_overlap if chunk_overlap is not None else settings.CHUNK_OVERLAP
        )

    @staticmethod
    def _sanitize_original_filename(raw_filename: str | None) -> str:
        """Normalize upload filename, stripping path segments and control characters."""
        base = Path((raw_filename or "").replace("\x00", "")).name
        cleaned = re.sub(r"[\x00-\x1f\x7f]+", "", base).strip()
        if len(cleaned) > 255:
            stem = Path(cleaned).stem[:240]
            suffix = Path(cleaned).suffix[:15]
            cleaned = f"{stem}{suffix}"
        return cleaned

    def resolve_safe_path(self, stored_filename: str) -> Path:
        """Resolve a stored filename strictly inside self.upload_dir."""
        safe_name = Path((stored_filename or "").replace("\x00", "")).name
        if not safe_name or safe_name in {".", ".."}:
            raise PDFValidationError("Invalid stored filename.")
        root = self.upload_dir.resolve()
        candidate = (root / safe_name).resolve()
        if not candidate.is_relative_to(root):
            raise PDFValidationError("Invalid storage file path.")
        return candidate

    async def read_and_validate_upload(self, file: UploadFile) -> tuple[str, bytes]:
        """Validate filename, MIME type, size limit, and PDF magic header."""
        original_filename = self._sanitize_original_filename(file.filename)
        if not original_filename:
            raise PDFValidationError("A PDF filename is required.")

        if Path(original_filename).suffix.lower() != ".pdf":
            raise PDFValidationError("Only .pdf files are supported.")

        if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
            raise PDFValidationError("Unsupported file media type. Please upload a PDF.")

        chunks: list[bytes] = []
        total_size = 0
        read_chunk_size = 1024 * 1024  # 1 MB chunks

        while True:
            chunk = await file.read(read_chunk_size)
            if not chunk:
                break
            total_size += len(chunk)
            if total_size > self.max_upload_size_bytes:
                raise PDFTooLargeError(
                    f"File exceeds the maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB."
                )
            chunks.append(chunk)

        content = b"".join(chunks)
        if not content:
            raise PDFValidationError("Uploaded PDF file is empty.")

        # PDF specification allows the %PDF- header within the first 1024 bytes.
        if b"%PDF-" not in content[:1024]:
            raise PDFValidationError("Invalid PDF file content.")

        return original_filename, content

    def save_pdf(self, content: bytes, stored_filename: str) -> Path:
        """Persist PDF bytes to the dedicated local upload directory."""
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        destination = self.resolve_safe_path(stored_filename)
        destination.write_bytes(content)
        return destination

    def delete_stored_file(self, stored_filename: str) -> None:
        """Delete a stored PDF file from local storage if it exists."""
        target = self.resolve_safe_path(stored_filename)
        if target.exists() and target.is_file():
            target.unlink()

    def extract_pages(
        self,
        file_path: Path,
        original_filename: str,
    ) -> tuple[list[Document], int]:
        """Extract text page-by-page using PyPDFLoader while preserving metadata."""
        try:
            loader = PyPDFLoader(str(file_path), mode="page")
            raw_pages = loader.load()
        except Exception as exc:
            raise PDFProcessingError("Unable to extract text from the PDF file.") from exc

        total_pages = len(raw_pages)
        if total_pages == 0:
            raise PDFProcessingError("The PDF document contains no pages.")

        non_empty_pages: list[Document] = []
        for idx, page_doc in enumerate(raw_pages):
            text = (page_doc.page_content or "").strip()
            if not text:
                continue

            raw_page_num = page_doc.metadata.get("page", idx)
            page_number = (
                int(raw_page_num) + 1
                if isinstance(raw_page_num, int)
                else idx + 1
            )
            non_empty_pages.append(
                Document(
                    page_content=text,
                    metadata={
                        "source": original_filename,
                        "page": page_number,
                    },
                )
            )

        if not non_empty_pages:
            raise PDFProcessingError(
                "The PDF contains no extractable text (it may be scanned or empty)."
            )

        return non_empty_pages, total_pages

    def split_pages(
        self,
        pages: list[Document],
        *,
        document_id: str,
        user_id: str,
        original_filename: str,
    ) -> list[Document]:
        """Split extracted pages into chunks while enriching and preserving metadata."""
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            add_start_index=True,
        )
        raw_chunks = splitter.split_documents(pages)

        processed_chunks: list[Document] = []
        chunk_counter = 0
        for chunk in raw_chunks:
            cleaned_text = (chunk.page_content or "").strip()
            if not cleaned_text:
                continue

            page_number = int(chunk.metadata.get("page", 1))
            start_index = int(chunk.metadata.get("start_index", 0))
            chunk_id = f"{document_id}_chunk_{chunk_counter}"

            processed_chunks.append(
                Document(
                    page_content=cleaned_text,
                    metadata={
                        "chunk_id": chunk_id,
                        "document_id": document_id,
                        "user_id": user_id,
                        "source": original_filename,
                        "page": page_number,
                        "chunk_index": chunk_counter,
                        "start_index": start_index,
                    },
                )
            )
            chunk_counter += 1

        if not processed_chunks:
            raise PDFProcessingError("No non-empty text chunks could be generated.")

        return processed_chunks
