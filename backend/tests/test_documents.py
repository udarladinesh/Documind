"""Phase 3 PDF processing, Gemini embeddings, ChromaDB, and document API tests."""

import asyncio
import gc
import io
import json
import os
import secrets
import shutil
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

from bson import ObjectId
from chromadb.api.shared_system_client import SharedSystemClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from pymongo.errors import DuplicateKeyError

from app.api.documents import (
    get_embedding_service,
    get_pdf_service,
    get_vector_store_service,
)
from app.core.config import settings
from app.database import MongoDBManager, get_database
from app.main import app
from app.models.document import DocumentStatus
from app.services.embedding_service import EmbeddingService, EmbeddingServiceError
from app.services.pdf_service import PDFProcessingError, PDFService
from app.services.vector_store_service import VectorStoreService


def _build_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    """Create a valid PDF document in memory with optional blank pages."""
    writer = PdfWriter()
    for lines in pages_lines:
        if not lines:
            writer.add_blank_page(width=612, height=792)
            continue

        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        font_ref = writer._add_object(font)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
        )
        ops = ["BT", "/F1 12 Tf", "72 720 Td"]
        for idx, line in enumerate(lines):
            if idx > 0:
                ops.append("0 -16 Td")
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({escaped}) Tj")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)

    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class _DeterministicFakeEmbeddingService(EmbeddingService):
    """Deterministic embedding service double for offline Phase 3 tests."""

    def __init__(self) -> None:
        super().__init__(api_key="test-fake-key", model_name="models/gemini-embedding-001")
        self.calls: list[list[str]] = []

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            raise EmbeddingServiceError("No text chunks provided for embedding.")
        cleaned = [t.strip() for t in texts]
        if any(not t for t in cleaned):
            raise EmbeddingServiceError("Cannot generate embeddings for empty chunks.")
        self.calls.append(cleaned)
        return [
            [float((len(t) % 10) + 1), float((idx % 5) + 1), 0.5, 0.25]
            for idx, t in enumerate(cleaned)
        ]


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, field: str, direction: int) -> "_FakeCursor":
        reverse = direction < 0
        self._docs.sort(key=lambda d: d.get(field), reverse=reverse)
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return [dict(doc) for doc in self._docs]
        return [dict(doc) for doc in self._docs[:length]]


class _FakeAsyncCollection:
    def __init__(self, unique_fields: set[str] | None = None) -> None:
        self.documents: list[dict[str, Any]] = []
        self.unique_fields = unique_fields or set()

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.documents:
            if all(doc.get(k) == v for k, v in query.items()):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> _FakeCursor:
        matched = [
            dict(doc)
            for doc in self.documents
            if all(doc.get(k) == v for k, v in query.items())
        ]
        return _FakeCursor(matched)

    async def insert_one(self, document: dict[str, Any]) -> _InsertOneResult:
        for field in self.unique_fields:
            if field in document and any(
                existing.get(field) == document[field] for existing in self.documents
            ):
                raise DuplicateKeyError(f"Duplicate value for '{field}'.")
        stored = dict(document)
        if "_id" not in stored:
            stored["_id"] = ObjectId()
        self.documents.append(stored)
        return _InsertOneResult(stored["_id"])

    async def update_one(
        self,
        filter_query: dict[str, Any],
        update_doc: dict[str, Any],
    ) -> None:
        updates = update_doc.get("$set", {})
        for doc in self.documents:
            if all(doc.get(k) == v for k, v in filter_query.items()):
                doc.update(updates)
                return

    async def delete_one(self, filter_query: dict[str, Any]) -> None:
        self.documents = [
            doc
            for doc in self.documents
            if not all(doc.get(k) == v for k, v in filter_query.items())
        ]


class _FakeAsyncDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, _FakeAsyncCollection] = {
            "users": _FakeAsyncCollection(unique_fields={"email"}),
            "documents": _FakeAsyncCollection(),
        }

    def __getitem__(self, name: str) -> _FakeAsyncCollection:
        if name not in self._collections:
            self._collections[name] = _FakeAsyncCollection()
        return self._collections[name]


async def _asgi_request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], Any]:
    """Send an in-process ASGI HTTP request to the FastAPI app."""
    if json_body is not None:
        payload = json.dumps(json_body).encode("utf-8")
    elif raw_body is not None:
        payload = raw_body
    else:
        payload = b""

    req_headers: list[tuple[bytes, bytes]] = [
        (b"host", b"testserver"),
        (b"content-length", str(len(payload)).encode("ascii")),
    ]
    if json_body is not None:
        req_headers.append((b"content-type", b"application/json"))
    if headers:
        for k, v in headers.items():
            req_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": req_headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent_body = False

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": payload, "more_body": False}
        return {"type": "http.disconnect"}

    status_code = 500
    response_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = message["status"]
            response_headers.update(
                {
                    k.decode("latin-1").lower(): v.decode("latin-1")
                    for k, v in message.get("headers", [])
                }
            )
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    await app(scope, receive, send)
    text = b"".join(chunks).decode("utf-8")
    parsed = json.loads(text) if text else None
    return status_code, response_headers, parsed


def _build_multipart_body(
    field_name: str,
    filename: str,
    content_type: str,
    file_bytes: bytes,
) -> tuple[bytes, str]:
    """Construct a multipart/form-data payload without external dependencies."""
    boundary = f"----DocuMindBoundary{secrets.token_hex(8)}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


class PDFAndEmbeddingUnitTests(unittest.TestCase):
    """Unit tests for PDF extraction, chunking, and Gemini embedding handling."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_pdf_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_extract_pages_and_split_with_overlap_and_metadata(self) -> None:
        long_p1 = " ".join(f"alpha{i}" for i in range(60))
        long_p2 = " ".join(f"beta{i}" for i in range(40))
        pdf_bytes = _build_pdf_bytes([[long_p1], [long_p2], []])

        pdf_service = PDFService(
            upload_dir=self.temp_dir,
            chunk_size=120,
            chunk_overlap=30,
        )
        saved_path = pdf_service.save_pdf(pdf_bytes, "doc123.pdf")
        pages, total_pages = pdf_service.extract_pages(saved_path, "sample.pdf")

        self.assertEqual(total_pages, 3)
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0].metadata["page"], 1)
        self.assertEqual(pages[1].metadata["page"], 2)
        self.assertEqual(pages[0].metadata["source"], "sample.pdf")

        chunks = pdf_service.split_pages(
            pages,
            document_id="doc123",
            user_id="user456",
            original_filename="sample.pdf",
        )
        self.assertGreaterEqual(len(chunks), 4)

        page_one_chunks = [c for c in chunks if c.metadata["page"] == 1]
        self.assertGreaterEqual(len(page_one_chunks), 2)
        tail = page_one_chunks[0].page_content[-20:]
        self.assertIn(tail.strip(), page_one_chunks[1].page_content)

        seen_ids: set[str] = set()
        for idx, chunk in enumerate(chunks):
            self.assertEqual(chunk.metadata["document_id"], "doc123")
            self.assertEqual(chunk.metadata["user_id"], "user456")
            self.assertEqual(chunk.metadata["source"], "sample.pdf")
            self.assertEqual(chunk.metadata["chunk_index"], idx)
            self.assertEqual(chunk.metadata["chunk_id"], f"doc123_chunk_{idx}")
            self.assertNotIn(chunk.metadata["chunk_id"], seen_ids)
            seen_ids.add(chunk.metadata["chunk_id"])

    def test_completely_blank_pdf_is_rejected(self) -> None:
        blank_pdf = _build_pdf_bytes([[]])
        pdf_service = PDFService(upload_dir=self.temp_dir)
        saved_path = pdf_service.save_pdf(blank_pdf, "blank.pdf")
        with self.assertRaises(PDFProcessingError):
            pdf_service.extract_pages(saved_path, "blank.pdf")

    def test_embedding_service_validation_and_safe_error_handling(self) -> None:
        service_no_key = EmbeddingService(api_key="", model_name="models/gemini-embedding-001")
        with self.assertRaises(EmbeddingServiceError):
            service_no_key.embed_texts(["Valid chunk"])

        service = EmbeddingService(
            api_key="secret-test-key-do-not-leak",
            model_name="models/gemini-embedding-001",
        )
        with self.assertRaises(EmbeddingServiceError):
            service.embed_texts([])
        with self.assertRaises(EmbeddingServiceError):
            service.embed_texts(["Valid chunk", "   "])

        with patch("app.services.embedding_service.GoogleGenerativeAIEmbeddings") as mock_cls:
            instance = mock_cls.return_value
            instance.embed_documents.side_effect = RuntimeError(
                "Upstream error with secret-test-key-do-not-leak"
            )
            with self.assertRaises(EmbeddingServiceError) as ctx:
                service.embed_texts(["Chunk one"])
            self.assertNotIn("secret-test-key-do-not-leak", str(ctx.exception))

        service._embeddings_client = None
        with patch("app.services.embedding_service.GoogleGenerativeAIEmbeddings") as mock_cls:
            instance = mock_cls.return_value
            instance.embed_documents.return_value = [[0.1, 0.2, 0.3]]
            vectors = service.embed_texts(["Chunk one"])
            mock_cls.assert_called_once_with(
                model="models/gemini-embedding-001",
                api_key="secret-test-key-do-not-leak",
            )
            self.assertEqual(vectors, [[0.1, 0.2, 0.3]])


class ChromaPersistenceAndIsolationTests(unittest.TestCase):
    """Tests persistent ChromaDB storage and user-level isolation."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_chroma_test_"))
        self.pdf_dir = self.temp_dir / "uploads"
        self.chroma_dir = self.temp_dir / "chroma"

    def tearDown(self) -> None:
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_chromadb_persists_chunks_and_isolates_users(self) -> None:
        pdf_service = PDFService(upload_dir=self.pdf_dir, chunk_size=200, chunk_overlap=40)
        embed_service = _DeterministicFakeEmbeddingService()

        pdf_a = _build_pdf_bytes([["User Alpha private financial analysis."]])
        pdf_b = _build_pdf_bytes([["User Beta confidential product roadmap."]])

        path_a = pdf_service.save_pdf(pdf_a, "doc_a.pdf")
        path_b = pdf_service.save_pdf(pdf_b, "doc_b.pdf")

        pages_a, _ = pdf_service.extract_pages(path_a, "alpha.pdf")
        pages_b, _ = pdf_service.extract_pages(path_b, "beta.pdf")

        chunks_a = pdf_service.split_pages(
            pages_a, document_id="doc_a", user_id="user_a", original_filename="alpha.pdf"
        )
        chunks_b = pdf_service.split_pages(
            pages_b, document_id="doc_b", user_id="user_b", original_filename="beta.pdf"
        )

        store_writer = VectorStoreService(
            persist_directory=self.chroma_dir,
            collection_name="documind_test_collection",
        )
        store_writer.add_document_chunks(
            chunks_a, embed_service.embed_texts([c.page_content for c in chunks_a])
        )
        store_writer.add_document_chunks(
            chunks_b, embed_service.embed_texts([c.page_content for c in chunks_b])
        )

        # Simulate process restart / fresh instance reading persisted ChromaDB directory
        SharedSystemClient.clear_system_cache()
        store_reader = VectorStoreService(
            persist_directory=self.chroma_dir,
            collection_name="documind_test_collection",
        )

        user_a_chunks = store_reader.get_user_chunks("user_a")
        self.assertEqual(len(user_a_chunks["ids"]), len(chunks_a))
        self.assertTrue(
            all(meta["user_id"] == "user_a" for meta in user_a_chunks["metadatas"])
        )

        cross_access = store_reader.get_document_chunks("user_b", "doc_a")
        self.assertEqual(cross_access["ids"], [])

        store_reader.delete_document_chunks("user_a", "doc_a")
        self.assertEqual(store_reader.get_document_chunks("user_a", "doc_a")["ids"], [])
        self.assertEqual(
            len(store_reader.get_document_chunks("user_b", "doc_b")["ids"]),
            len(chunks_b),
        )


class DocumentAPITests(unittest.TestCase):
    """End-to-end API tests for document upload, listing, ownership, and deletion."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_api_test_"))
        self.upload_dir = self.temp_dir / "uploads"
        self.chroma_dir = self.temp_dir / "chroma"
        self.fake_db = _FakeAsyncDatabase()
        self.pdf_service = PDFService(
            upload_dir=self.upload_dir,
            max_upload_size_bytes=1024 * 1024,
            chunk_size=100,
            chunk_overlap=20,
        )
        self.embedding_service = _DeterministicFakeEmbeddingService()
        self.vector_service = VectorStoreService(
            persist_directory=self.chroma_dir,
            collection_name="documind_api_test_collection",
        )

        self._orig_secret = settings.JWT_SECRET_KEY
        settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)

        app.dependency_overrides[get_database] = lambda: self.fake_db
        app.dependency_overrides[get_pdf_service] = lambda: self.pdf_service
        app.dependency_overrides[get_embedding_service] = lambda: self.embedding_service
        app.dependency_overrides[get_vector_store_service] = lambda: self.vector_service

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.JWT_SECRET_KEY = self._orig_secret
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _register_and_login(self, name: str, email: str) -> str:
        password = "StrongPassword123!"
        reg_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/register",
                json_body={"name": name, "email": email, "password": password},
            )
        )
        self.assertEqual(reg_status, 201)
        login_status, _, login_data = asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/login",
                json_body={"email": email, "password": password},
            )
        )
        self.assertEqual(login_status, 200)
        return login_data["access_token"]

    def _upload_file(
        self,
        *,
        token: str | None,
        filename: str,
        content_type: str,
        file_bytes: bytes,
    ) -> tuple[int, Any]:
        body, multipart_header = _build_multipart_body(
            "file", filename, content_type, file_bytes
        )
        headers = {"Content-Type": multipart_header}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        status_code, _, data = asyncio.run(
            _asgi_request(
                "POST",
                "/api/documents/upload",
                raw_body=body,
                headers=headers,
            )
        )
        return status_code, data

    def test_upload_requires_auth_and_rejects_invalid_and_corrupted_files(self) -> None:
        valid_pdf = _build_pdf_bytes([["Valid content"]])
        unauth_status, _ = self._upload_file(
            token=None,
            filename="test.pdf",
            content_type="application/pdf",
            file_bytes=valid_pdf,
        )
        self.assertEqual(unauth_status, 401)

        token = self._register_and_login("Alice", "alice@example.com")

        txt_status, _ = self._upload_file(
            token=token,
            filename="notes.txt",
            content_type="text/plain",
            file_bytes=b"plain text",
        )
        self.assertEqual(txt_status, 400)

        fake_pdf_status, _ = self._upload_file(
            token=token,
            filename="fake.pdf",
            content_type="application/pdf",
            file_bytes=b"Not actually a PDF header",
        )
        self.assertEqual(fake_pdf_status, 400)

        oversized_status, _ = self._upload_file(
            token=token,
            filename="huge.pdf",
            content_type="application/pdf",
            file_bytes=b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 10)),
        )
        self.assertEqual(oversized_status, 413)

        corrupt_status, _ = self._upload_file(
            token=token,
            filename="corrupt.pdf",
            content_type="application/pdf",
            file_bytes=b"%PDF-1.4\ncorrupted-binary-body-without-xref",
        )
        self.assertEqual(corrupt_status, 422)

        failed_docs = self.fake_db["documents"].documents
        self.assertEqual(len(failed_docs), 1)
        self.assertEqual(failed_docs[0]["status"], DocumentStatus.FAILED.value)
        self.assertFalse(
            (self.upload_dir / failed_docs[0]["stored_filename"]).exists()
        )

    def test_upload_list_get_ownership_and_delete_flow(self) -> None:
        token_a = self._register_and_login("User A", "usera@example.com")
        token_b = self._register_and_login("User B", "userb@example.com")

        pdf_bytes = _build_pdf_bytes(
            [
                [" ".join(f"DocuMindPage1Word{i}" for i in range(25))],
                [" ".join(f"DocuMindPage2Word{i}" for i in range(15))],
                [],
            ]
        )

        upload_status, upload_data = self._upload_file(
            token=token_a,
            filename="quarterly_report.pdf",
            content_type="application/pdf",
            file_bytes=pdf_bytes,
        )
        self.assertEqual(upload_status, 201)
        doc = upload_data["document"]
        doc_id = doc["id"]
        user_a_id = doc["user_id"]

        self.assertEqual(doc["original_filename"], "quarterly_report.pdf")
        self.assertEqual(doc["status"], DocumentStatus.COMPLETED.value)
        self.assertEqual(doc["total_pages"], 3)
        self.assertGreaterEqual(doc["total_chunks"], 2)
        self.assertTrue((self.upload_dir / doc["stored_filename"]).exists())

        stored_vectors = self.vector_service.get_document_chunks(user_a_id, doc_id)
        self.assertEqual(len(stored_vectors["ids"]), doc["total_chunks"])

        # List isolation
        list_a_status, _, list_a = asyncio.run(
            _asgi_request(
                "GET",
                "/api/documents",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(list_a_status, 200)
        self.assertEqual(list_a["total"], 1)
        self.assertEqual(list_a["documents"][0]["id"], doc_id)

        list_b_status, _, list_b = asyncio.run(
            _asgi_request(
                "GET",
                "/api/documents",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(list_b_status, 200)
        self.assertEqual(list_b["total"], 0)

        # Single document retrieval & ownership protection
        get_a_status, _, get_a = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(get_a_status, 200)
        self.assertEqual(get_a["id"], doc_id)

        get_b_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(get_b_status, 403)

        # PDF file streaming ownership check
        file_a_status, file_a_headers, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{doc_id}/file",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(file_a_status, 200)
        self.assertEqual(file_a_headers.get("content-type"), "application/pdf")

        file_b_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{doc_id}/file",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(file_b_status, 403)

        # Another user cannot delete User A's document
        del_b_status, _, _ = asyncio.run(
            _asgi_request(
                "DELETE",
                f"/api/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(del_b_status, 403)
        self.assertTrue((self.upload_dir / doc["stored_filename"]).exists())
        self.assertEqual(
            len(self.vector_service.get_document_chunks(user_a_id, doc_id)["ids"]),
            doc["total_chunks"],
        )

        # Owner deletes document: removes MongoDB record, PDF file, and ChromaDB chunks
        del_a_status, _, del_a = asyncio.run(
            _asgi_request(
                "DELETE",
                f"/api/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(del_a_status, 200)
        self.assertEqual(del_a["document_id"], doc_id)
        self.assertFalse((self.upload_dir / doc["stored_filename"]).exists())
        self.assertEqual(
            self.vector_service.get_document_chunks(user_a_id, doc_id)["ids"],
            [],
        )

        after_del_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(after_del_status, 404)


@unittest.skipUnless(
    bool(os.getenv("MONGODB_URI") or settings.MONGODB_URI),
    "MONGODB_URI is not configured; skipping live MongoDB Atlas Phase 3 test.",
)
class LiveMongoDocumentIntegrationTestCase(unittest.TestCase):
    """Live MongoDB Atlas + persistent ChromaDB test in a separate test database."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_live_test_"))
        self.upload_dir = self.temp_dir / "uploads"
        self.chroma_dir = self.temp_dir / "chroma"
        self._orig_db = settings.MONGODB_DATABASE
        self._orig_secret = settings.JWT_SECRET_KEY
        settings.MONGODB_DATABASE = f"{self._orig_db}_test"
        if not settings.JWT_SECRET_KEY:
            settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.MONGODB_DATABASE = self._orig_db
        settings.JWT_SECRET_KEY = self._orig_secret
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_live_mongo_auth_and_document_lifecycle(self) -> None:
        async def _run() -> None:
            manager = MongoDBManager()
            await manager.connect()
            try:
                assert manager.database is not None
                pdf_service = PDFService(upload_dir=self.upload_dir)
                embed_service = (
                    EmbeddingService()
                    if settings.GOOGLE_API_KEY.strip()
                    else _DeterministicFakeEmbeddingService()
                )
                vector_service = VectorStoreService(
                    persist_directory=self.chroma_dir,
                    collection_name="documind_live_test_collection",
                )

                app.dependency_overrides[get_database] = lambda: manager.database
                app.dependency_overrides[get_pdf_service] = lambda: pdf_service
                app.dependency_overrides[get_embedding_service] = lambda: embed_service
                app.dependency_overrides[get_vector_store_service] = lambda: vector_service

                email = f"live_{secrets.token_hex(4)}@example.com"
                password = "LiveTestPassword123!"
                reg_status, _, _ = await _asgi_request(
                    "POST",
                    "/api/auth/register",
                    json_body={"name": "Live User", "email": email, "password": password},
                )
                self.assertEqual(reg_status, 201)

                login_status, _, login_data = await _asgi_request(
                    "POST",
                    "/api/auth/login",
                    json_body={"email": email, "password": password},
                )
                self.assertEqual(login_status, 200)
                token = login_data["access_token"]

                body, content_type = _build_multipart_body(
                    "file",
                    "live_test.pdf",
                    "application/pdf",
                    _build_pdf_bytes([["Live MongoDB and ChromaDB integration test."]]),
                )
                up_status, _, up_data = await _asgi_request(
                    "POST",
                    "/api/documents/upload",
                    raw_body=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": content_type,
                    },
                )
                self.assertEqual(up_status, 201)
                doc_id = up_data["document"]["id"]
                self.assertEqual(up_data["document"]["status"], DocumentStatus.COMPLETED.value)

                list_status, _, list_data = await _asgi_request(
                    "GET",
                    "/api/documents",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(list_status, 200)
                self.assertEqual(list_data["total"], 1)

                del_status, _, _ = await _asgi_request(
                    "DELETE",
                    f"/api/documents/{doc_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(del_status, 200)
            finally:
                if manager.database is not None:
                    await manager.database.drop_collection("documents")
                    await manager.database.drop_collection("users")
                await manager.close()

        asyncio.run(_run())
