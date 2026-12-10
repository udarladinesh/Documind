"""Phase 8 security, reliability, path safety, and RAG relevance threshold tests."""

import asyncio
import gc
import io
import json
import secrets
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from bson import ObjectId
from chromadb.api.shared_system_client import SharedSystemClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from pymongo.errors import DuplicateKeyError

from app.api.deps import (
    get_embedding_service,
    get_llm_service,
    get_pdf_service,
    get_vector_store_service,
)
from app.core.config import settings
from app.database import get_database
from app.main import app
from app.models.document import DocumentStatus
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService, LLMServiceError
from app.services.pdf_service import PDFService, PDFValidationError
from app.services.rag_service import NO_ANSWER_MESSAGE, RAGService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store_service import VectorStoreService
from app.utils.security import SecurityConfigError, create_access_token, decode_access_token


class _StrictEmbeddings(Embeddings):
    """Deterministic embeddings with distinct orthogonal vectors for relevance testing."""

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        if "stipend" in lower or "remote" in lower:
            return [1.0, 0.0, 0.0, 0.0]
        if "ice cream" in lower or "banana" in lower:
            return [0.0, 0.0, 1.0, 1.0]
        return [0.0, 1.0, 0.0, 0.0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


class _StrictEmbeddingService(EmbeddingService):
    def __init__(self) -> None:
        super().__init__(api_key="test-key", model_name="models/gemini-embedding-001")
        self._emb = _StrictEmbeddings()

    def get_embedding_function(self) -> Embeddings:  # type: ignore[override]
        return self._emb

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return self._emb.embed_documents(texts)


class _RecordingChatModel(BaseChatModel):
    _calls: list[list[BaseMessage]] = PrivateAttr(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "recording-chat"

    @property
    def calls(self) -> list[list[BaseMessage]]:
        return self._calls

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self._calls.append(list(messages))
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="Grounded answer."))]
        )


class _FakeLLMService(LLMService):
    def __init__(self, model: BaseChatModel) -> None:
        super().__init__(api_key="test-key", model_name="gemini-3.5-flash")
        self._model = model

    def get_chat_model(self) -> BaseChatModel:
        return self._model


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]]) -> None:
        self._docs = docs

    def sort(self, field: str, direction: int) -> "_FakeCursor":
        self._docs.sort(key=lambda d: d.get(field), reverse=direction < 0)
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        return [dict(d) for d in (self._docs if length is None else self._docs[:length])]


def _match(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, val in query.items():
        if isinstance(val, dict) and "$in" in val:
            if doc.get(key) not in val["$in"]:
                return False
        elif doc.get(key) != val:
            return False
    return True


class _FakeCollection:
    def __init__(self, unique: set[str] | None = None) -> None:
        self.documents: list[dict[str, Any]] = []
        self.unique = unique or set()

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.documents:
            if _match(doc, query):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> _FakeCursor:
        return _FakeCursor([dict(d) for d in self.documents if _match(d, query)])

    async def insert_one(self, document: dict[str, Any]) -> _InsertOneResult:
        for field in self.unique:
            if field in document and any(d.get(field) == document[field] for d in self.documents):
                raise DuplicateKeyError("Duplicate key")
        stored = dict(document)
        stored.setdefault("_id", ObjectId())
        self.documents.append(stored)
        return _InsertOneResult(stored["_id"])

    async def update_one(self, f: dict[str, Any], u: dict[str, Any], upsert: bool = False) -> None:
        for doc in self.documents:
            if _match(doc, f):
                doc.update(u.get("$set", {}))
                return
        if upsert:
            doc = {**f, **u.get("$set", {})}
            doc.setdefault("_id", ObjectId())
            self.documents.append(doc)

    async def delete_one(self, f: dict[str, Any]) -> None:
        self.documents = [d for d in self.documents if not _match(d, f)]


class _FakeDB:
    def __init__(self) -> None:
        self._cols = {
            "users": _FakeCollection({"email"}),
            "documents": _FakeCollection(),
            "conversations": _FakeCollection(),
            "messages": _FakeCollection(),
            "document_summaries": _FakeCollection(),
        }

    def __getitem__(self, name: str) -> _FakeCollection:
        return self._cols.setdefault(name, _FakeCollection())


def _build_pdf_bytes(text: str) -> bytes:
    writer = PdfWriter()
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
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


async def _asgi_request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    payload = json.dumps(json_body).encode("utf-8") if json_body is not None else (raw_body or b"")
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
        "asgi": {"version": "3.0", "spec_version": "2.4"},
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

    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": payload, "more_body": False}
        return {"type": "http.disconnect"}

    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def send(msg: dict[str, Any]) -> None:
        nonlocal status_code
        if msg["type"] == "http.response.start":
            status_code = msg["status"]
            resp_headers.update(
                {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in msg.get("headers", [])}
            )
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    await app(scope, receive, send)
    return status_code, resp_headers, b"".join(chunks)


class SecurityAndReliabilityAuditTests(unittest.TestCase):
    """Tests Phase 8 security hardening, path safety, relevance threshold, and error handling."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_p8_sec_"))
        self.fake_db = _FakeDB()
        self.pdf_service = PDFService(upload_dir=self.temp_dir / "uploads")
        self.embed_service = _StrictEmbeddingService()
        self.vector_service = VectorStoreService(
            persist_directory=self.temp_dir / "chroma",
            collection_name="documind_p8_collection",
            embedding_function=self.embed_service.get_embedding_function(),
        )
        self.chat_model = _RecordingChatModel()
        self.llm_service = _FakeLLMService(self.chat_model)

        self._orig_secret = settings.JWT_SECRET_KEY
        self._orig_alg = settings.JWT_ALGORITHM
        self._orig_threshold = settings.RETRIEVAL_SCORE_THRESHOLD
        settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)
        settings.JWT_ALGORITHM = "HS256"
        settings.RETRIEVAL_SCORE_THRESHOLD = 0.60

        app.dependency_overrides[get_database] = lambda: self.fake_db
        app.dependency_overrides[get_pdf_service] = lambda: self.pdf_service
        app.dependency_overrides[get_embedding_service] = lambda: self.embed_service
        app.dependency_overrides[get_vector_store_service] = lambda: self.vector_service
        app.dependency_overrides[get_llm_service] = lambda: self.llm_service

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.JWT_SECRET_KEY = self._orig_secret
        settings.JWT_ALGORITHM = self._orig_alg
        settings.RETRIEVAL_SCORE_THRESHOLD = self._orig_threshold
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_jwt_rejects_none_algorithm_wrong_type_and_expired_tokens(self) -> None:
        orig_alg = settings.JWT_ALGORITHM
        settings.JWT_ALGORITHM = "none"
        try:
            with self.assertRaises(SecurityConfigError):
                create_access_token("user_1")
        finally:
            settings.JWT_ALGORITHM = orig_alg

        refresh_style_token = jwt.encode(
            {
                "sub": "user_1",
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
                "type": "refresh",
            },
            settings.JWT_SECRET_KEY,
            algorithm="HS256",
        )
        with self.assertRaises(jwt.InvalidTokenError):
            decode_access_token(refresh_style_token)

        expired = create_access_token("user_1", expires_delta=timedelta(minutes=-1))
        status_code, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                "/api/auth/me",
                headers={"Authorization": f"Bearer {expired}"},
            )
        )
        self.assertEqual(status_code, 401)

    def test_security_headers_and_cors_present(self) -> None:
        status_code, headers, _ = asyncio.run(
            _asgi_request(
                "GET",
                "/api/health",
                headers={"Origin": "http://localhost:5173"},
            )
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertEqual(headers.get("referrer-policy"), "strict-origin-when-cross-origin")
        self.assertEqual(headers.get("access-control-allow-origin"), "http://localhost:5173")

    def test_path_traversal_sanitization_and_unready_file_block(self) -> None:
        cleaned = self.pdf_service._sanitize_original_filename("../../evil\x00\nfile.pdf")
        self.assertEqual(cleaned, "evilfile.pdf")

        with self.assertRaises(PDFValidationError):
            self.pdf_service.resolve_safe_path("..")

        safe_path = self.pdf_service.resolve_safe_path("../../nested/65f000000000000000000001.pdf")
        self.assertTrue(safe_path.is_relative_to(self.pdf_service.upload_dir.resolve()))

        # Register user and create an unready (PROCESSING) document
        pw = "StrongPassword123!"
        asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/register",
                json_body={"name": "Sec User", "email": "sec@example.com", "password": pw},
            )
        )
        _, _, login_raw = asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/login",
                json_body={"email": "sec@example.com", "password": pw},
            )
        )
        token = json.loads(login_raw.decode("utf-8"))["access_token"]
        user_id = str(self.fake_db["users"].documents[0]["_id"])

        unready_id = ObjectId()
        self.fake_db["documents"].documents.append(
            {
                "_id": unready_id,
                "user_id": user_id,
                "original_filename": "pending.pdf",
                "stored_filename": f"{unready_id}.pdf",
                "file_size": 100,
                "status": DocumentStatus.PROCESSING.value,
                "total_pages": 0,
                "total_chunks": 0,
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        )
        self.pdf_service.save_pdf(_build_pdf_bytes("Pending content"), f"{unready_id}.pdf")

        file_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/documents/{unready_id}/file",
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(file_status, 404)

        chat_unready_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "What is inside?", "document_ids": [str(unready_id)]},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(chat_unready_status, 422)

    def test_relevance_threshold_filters_irrelevant_queries_and_abstains(self) -> None:
        chunk = Document(
            page_content="Remote work stipend is 500 USD per year.",
            metadata={
                "chunk_id": "d1_chunk_0",
                "document_id": "d1",
                "user_id": "user_rel",
                "source": "policy.pdf",
                "page": 1,
                "chunk_index": 0,
            },
        )
        self.vector_service.add_document_chunks(
            [chunk],
            self.embed_service.embed_texts([chunk.page_content]),
        )

        retrieval = RetrievalService(self.vector_service)
        rag = RAGService(retrieval, self.llm_service)
        chain = rag.build_lcel_chain(user_id="user_rel")

        # Irrelevant query has orthogonal vector -> distance ~1.73 -> relevance ~0.366 < 0.60
        irrelevant_res = asyncio.run(
            chain.ainvoke(
                {
                    "question": "What is the CEO's favorite ice cream flavor?",
                    "retrieval_query": "What is the CEO's favorite ice cream flavor?",
                    "chat_history": [],
                }
            )
        )
        self.assertEqual(irrelevant_res["docs"], [])
        self.assertEqual(irrelevant_res["answer"], NO_ANSWER_MESSAGE)
        self.assertEqual(len(self.chat_model.calls), 0)

        # Relevant query matches vector -> distance 0.0 -> relevance 1.0 >= 0.60
        relevant_res = asyncio.run(
            chain.ainvoke(
                {
                    "question": "What is the remote work stipend?",
                    "retrieval_query": "What is the remote work stipend?",
                    "chat_history": [],
                }
            )
        )
        self.assertEqual(len(relevant_res["docs"]), 1)
        self.assertEqual(relevant_res["answer"], "Grounded answer.")
        self.assertEqual(len(self.chat_model.calls), 1)

    def test_llm_error_never_leaks_api_key(self) -> None:
        class _ExplodingChatModel(BaseChatModel):
            @property
            def _llm_type(self) -> str:
                return "exploding"

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                raise RuntimeError("Upstream error containing AIzaSyFakeSecretKey12345")

        class _ExplodingLLMService(LLMService):
            def get_chat_model(self) -> BaseChatModel:
                return _ExplodingChatModel()

        pw = "StrongPassword123!"
        asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/register",
                json_body={"name": "Err User", "email": "err@example.com", "password": pw},
            )
        )
        _, _, login_raw = asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/login",
                json_body={"email": "err@example.com", "password": pw},
            )
        )
        token = json.loads(login_raw.decode("utf-8"))["access_token"]
        user_id = str(self.fake_db["users"].documents[0]["_id"])

        doc_id = ObjectId()
        self.fake_db["documents"].documents.append(
            {
                "_id": doc_id,
                "user_id": user_id,
                "original_filename": "policy.pdf",
                "stored_filename": f"{doc_id}.pdf",
                "file_size": 100,
                "status": DocumentStatus.COMPLETED.value,
                "total_pages": 1,
                "total_chunks": 1,
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        )
        self.vector_service.add_document_chunks(
            [
                Document(
                    page_content="Remote stipend is 500 USD.",
                    metadata={
                        "chunk_id": f"{doc_id}_chunk_0",
                        "document_id": str(doc_id),
                        "user_id": user_id,
                        "source": "policy.pdf",
                        "page": 1,
                        "chunk_index": 0,
                    },
                )
            ],
            self.embed_service.embed_texts(["Remote stipend is 500 USD."]),
        )

        app.dependency_overrides[get_llm_service] = lambda: _ExplodingLLMService(api_key="x")
        status_code, _, raw = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "What is the stipend?", "document_ids": [str(doc_id)]},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(status_code, 502)
        self.assertNotIn("AIzaSyFakeSecretKey12345", raw.decode("utf-8"))
