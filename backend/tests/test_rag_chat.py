"""Phase 4 RAG, LCEL chain, citations, and conversation history tests."""

import asyncio
import gc
import io
import json
import os
import secrets
import shutil
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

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

from app.api.chat import get_llm_service
from app.api.documents import (
    get_embedding_service,
    get_pdf_service,
    get_vector_store_service,
)
from app.core.config import settings
from app.database import MongoDBManager, get_database
from app.main import app
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService, LLMServiceError
from app.services.pdf_service import PDFService
from app.services.rag_service import (
    NO_ANSWER_MESSAGE,
    RAGService,
    extract_citations,
)
from app.services.retrieval_service import RetrievalService
from app.services.vector_store_service import VectorStoreService


class _KeywordEmbeddings(Embeddings):
    """Deterministic keyword-sensitive embeddings for offline similarity retrieval tests."""

    _VOCAB = ("revenue", "architecture", "security", "banana", "alpha", "beta")

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        vec = [float(lower.count(term) + 0.05) for term in self._VOCAB]
        return vec

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


class _DeterministicEmbeddingService(EmbeddingService):
    def __init__(self) -> None:
        super().__init__(api_key="test-fake-key", model_name="models/gemini-embedding-001")
        self._fake = _KeywordEmbeddings()

    def get_embedding_function(self) -> Embeddings:  # type: ignore[override]
        return self._fake

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return self._fake.embed_documents(texts)


class _CapturingFakeChatModel(BaseChatModel):
    """Fake LangChain BaseChatModel that records prompts and returns scripted answers."""

    responses: list[str]
    _calls: list[list[BaseMessage]] = PrivateAttr(default_factory=list)
    _idx: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "capturing-fake-chat"

    @property
    def recorded_calls(self) -> list[list[BaseMessage]]:
        return self._calls

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self._calls.append(list(messages))
        text = self.responses[min(self._idx, len(self.responses) - 1)]
        self._idx += 1
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


class _FakeLLMService(LLMService):
    def __init__(self, model: BaseChatModel) -> None:
        super().__init__(api_key="test-fake-key", model_name="gemini-2.5-flash")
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

    def limit(self, count: int) -> "_FakeCursor":
        self._docs = self._docs[:count]
        return self

    async def to_list(self, length: int | None = None) -> list[dict[str, Any]]:
        if length is None:
            return [dict(doc) for doc in self._docs]
        return [dict(doc) for doc in self._docs[:length]]


def _matches_filter(doc: dict[str, Any], query: dict[str, Any]) -> bool:
    for key, expected in query.items():
        if isinstance(expected, dict) and "$in" in expected:
            if doc.get(key) not in expected["$in"]:
                return False
        elif doc.get(key) != expected:
            return False
    return True


class _FakeAsyncCollection:
    def __init__(self, unique_fields: set[str] | None = None) -> None:
        self.documents: list[dict[str, Any]] = []
        self.unique_fields = unique_fields or set()

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.documents:
            if _matches_filter(doc, query):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> _FakeCursor:
        matched = [dict(doc) for doc in self.documents if _matches_filter(doc, query)]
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
            if _matches_filter(doc, filter_query):
                doc.update(updates)
                return

    async def delete_one(self, filter_query: dict[str, Any]) -> None:
        for idx, doc in enumerate(self.documents):
            if _matches_filter(doc, filter_query):
                self.documents.pop(idx)
                return

    async def delete_many(self, filter_query: dict[str, Any]) -> None:
        self.documents = [
            doc for doc in self.documents if not _matches_filter(doc, filter_query)
        ]


class _FakeAsyncDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, _FakeAsyncCollection] = {
            "users": _FakeAsyncCollection(unique_fields={"email"}),
            "documents": _FakeAsyncCollection(),
            "conversations": _FakeAsyncCollection(),
            "messages": _FakeAsyncCollection(),
        }

    def __getitem__(self, name: str) -> _FakeAsyncCollection:
        if name not in self._collections:
            self._collections[name] = _FakeAsyncCollection()
        return self._collections[name]


def _build_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    writer = PdfWriter()
    for lines in pages_lines:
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
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _build_multipart_body(
    field_name: str,
    filename: str,
    content_type: str,
    file_bytes: bytes,
) -> tuple[bytes, str]:
    boundary = f"----DocuMindBoundary{secrets.token_hex(8)}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


async def _asgi_request(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], Any]:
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


class LLMAndRetrievalUnitTests(unittest.TestCase):
    """Unit tests for LLMService, ChromaDB retriever filtering, citations, and LCEL."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_rag_unit_"))
        self.embed_service = _DeterministicEmbeddingService()
        self.vector_service = VectorStoreService(
            persist_directory=self.temp_dir / "chroma",
            collection_name="documind_rag_unit_collection",
            embedding_function=self.embed_service.get_embedding_function(),
        )
        self.retrieval_service = RetrievalService(self.vector_service)

        chunks = [
            Document(
                page_content="Annual revenue grew by 25 percent in Q4.",
                metadata={
                    "chunk_id": "doc1_chunk_0",
                    "document_id": "doc1",
                    "user_id": "user_a",
                    "source": "financials.pdf",
                    "page": 2,
                    "chunk_index": 0,
                },
            ),
            Document(
                page_content="System architecture uses FastAPI and MongoDB Atlas.",
                metadata={
                    "chunk_id": "doc2_chunk_0",
                    "document_id": "doc2",
                    "user_id": "user_a",
                    "source": "architecture.pdf",
                    "page": 1,
                    "chunk_index": 0,
                },
            ),
            Document(
                page_content="User B secret revenue report is 99 million.",
                metadata={
                    "chunk_id": "doc3_chunk_0",
                    "document_id": "doc3",
                    "user_id": "user_b",
                    "source": "secret_b.pdf",
                    "page": 5,
                    "chunk_index": 0,
                },
            ),
        ]
        self.vector_service.add_document_chunks(
            chunks,
            self.embed_service.embed_texts([c.page_content for c in chunks]),
        )

    def tearDown(self) -> None:
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_llm_service_config_and_safe_errors(self) -> None:
        no_key = LLMService(api_key="", model_name="gemini-2.5-flash", temperature=0.2)
        with self.assertRaises(LLMServiceError):
            no_key.get_chat_model()

        with patch("app.services.llm_service.ChatGoogleGenerativeAI") as mock_chat:
            service = LLMService(
                api_key="super-secret-gemini-key",
                model_name="gemini-2.5-flash",
                temperature=0.1,
            )
            service.get_chat_model()
            mock_chat.assert_called_once_with(
                model="gemini-2.5-flash",
                api_key="super-secret-gemini-key",
                temperature=0.1,
                request_timeout=settings.LLM_REQUEST_TIMEOUT_SECONDS,
            )

            mock_chat.side_effect = RuntimeError("Bad super-secret-gemini-key")
            service._chat_model = None
            with self.assertRaises(LLMServiceError) as ctx:
                service.get_chat_model()
            self.assertNotIn("super-secret-gemini-key", str(ctx.exception))

    def test_llm_service_fallback_on_quota_error(self) -> None:
        from langchain_core.prompts import ChatPromptTemplate
        from pydantic import BaseModel

        class _Out(BaseModel):
            answer: str

        class _RateLimitChatModel(BaseChatModel):
            @property
            def _llm_type(self) -> str:
                return "rate-limit-chat"

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded")

        class _OkChatModel(BaseChatModel):
            @property
            def _llm_type(self) -> str:
                return "ok-chat"

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                return ChatResult(
                    generations=[ChatGeneration(message=AIMessage(content='{"answer": "ok"}'))]
                )

        with patch("app.services.llm_service.ChatGoogleGenerativeAI") as mock_chat:
            mock_chat.side_effect = [_RateLimitChatModel(), _OkChatModel()]
            service = LLMService(
                api_key="test-key",
                model_name="gemini-3.5-flash",
                fallback_models=["gemini-3.5-flash-lite"],
            )
            prompt = ChatPromptTemplate.from_messages([("human", "{q}")])
            out = asyncio.run(
                service.ainvoke_structured_json(prompt, {"q": "hi"}, _Out)
            )
            self.assertEqual(out.answer, "ok")
            self.assertEqual(mock_chat.call_count, 2)

    def test_retriever_user_isolation_and_document_filtering(self) -> None:
        all_a = asyncio.run(
            self.retrieval_service.retrieve_chunks(
                user_id="user_a",
                query="revenue",
                top_k=4,
            )
        )
        self.assertTrue(all(doc.metadata["user_id"] == "user_a" for doc in all_a))
        self.assertFalse(any(doc.metadata["document_id"] == "doc3" for doc in all_a))

        filtered_doc2 = asyncio.run(
            self.retrieval_service.retrieve_chunks(
                user_id="user_a",
                query="revenue architecture",
                document_ids=["doc2"],
                top_k=4,
            )
        )
        self.assertEqual(len(filtered_doc2), 1)
        self.assertEqual(filtered_doc2[0].metadata["document_id"], "doc2")
        self.assertEqual(filtered_doc2[0].metadata["page"], 1)

        empty_other_user = asyncio.run(
            self.retrieval_service.retrieve_chunks(
                user_id="user_c",
                query="revenue",
                top_k=4,
            )
        )
        self.assertEqual(empty_other_user, [])

    def test_citation_deduplication_and_no_answer_lcel_branch(self) -> None:
        dup_docs = [
            Document(
                page_content="First chunk on page 2.",
                metadata={
                    "document_id": "d1",
                    "source": "spec.pdf",
                    "page": 2,
                    "chunk_id": "d1_chunk_0",
                },
            ),
            Document(
                page_content="Second overlapping chunk on page 2.",
                metadata={
                    "document_id": "d1",
                    "source": "spec.pdf",
                    "page": 2,
                    "chunk_id": "d1_chunk_1",
                },
            ),
            Document(
                page_content="Chunk on page 4.",
                metadata={
                    "document_id": "d1",
                    "source": "spec.pdf",
                    "page": 4,
                    "chunk_id": "d1_chunk_2",
                },
            ),
        ]
        citations = extract_citations(dup_docs)
        self.assertEqual(len(citations), 2)
        self.assertEqual(citations[0].page, 2)
        self.assertEqual(citations[0].chunk_id, "d1_chunk_0")
        self.assertEqual(citations[1].page, 4)

        fake_llm = _CapturingFakeChatModel(responses=["Should not be called"])
        rag = RAGService(self.retrieval_service, _FakeLLMService(fake_llm))
        chain = rag.build_lcel_chain(user_id="user_without_docs")
        result = asyncio.run(
            chain.ainvoke(
                {
                    "question": "What is the revenue?",
                    "retrieval_query": "What is the revenue?",
                    "chat_history": [],
                }
            )
        )
        self.assertEqual(result["docs"], [])
        self.assertEqual(result["answer"], NO_ANSWER_MESSAGE)
        self.assertEqual(len(fake_llm.recorded_calls), 0)


class ChatAPITests(unittest.TestCase):
    """End-to-end API tests for /api/chat/*, follow-ups, citations, and isolation."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_chat_api_"))
        self.fake_db = _FakeAsyncDatabase()
        self.pdf_service = PDFService(
            upload_dir=self.temp_dir / "uploads",
            chunk_size=300,
            chunk_overlap=50,
        )
        self.embed_service = _DeterministicEmbeddingService()
        self.vector_service = VectorStoreService(
            persist_directory=self.temp_dir / "chroma",
            collection_name="documind_chat_api_collection",
            embedding_function=self.embed_service.get_embedding_function(),
        )
        self.fake_chat_model = _CapturingFakeChatModel(
            responses=[
                "Revenue grew by 25% in Q4.",
                "The second point refers to the 25% Q4 revenue increase.",
            ]
        )

        self._orig_secret = settings.JWT_SECRET_KEY
        self._orig_max_hist = settings.MAX_HISTORY_MESSAGES
        settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)
        settings.MAX_HISTORY_MESSAGES = 4

        app.dependency_overrides[get_database] = lambda: self.fake_db
        app.dependency_overrides[get_pdf_service] = lambda: self.pdf_service
        app.dependency_overrides[get_embedding_service] = lambda: self.embed_service
        app.dependency_overrides[get_vector_store_service] = lambda: self.vector_service
        app.dependency_overrides[get_llm_service] = lambda: _FakeLLMService(
            self.fake_chat_model
        )

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.JWT_SECRET_KEY = self._orig_secret
        settings.MAX_HISTORY_MESSAGES = self._orig_max_hist
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _register_and_login(self, name: str, email: str) -> str:
        password = "StrongPassword123!"
        asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/register",
                json_body={"name": name, "email": email, "password": password},
            )
        )
        _, _, login_data = asyncio.run(
            _asgi_request(
                "POST",
                "/api/auth/login",
                json_body={"email": email, "password": password},
            )
        )
        return login_data["access_token"]

    def _upload_pdf(self, token: str, filename: str, pages: list[list[str]]) -> str:
        body, content_type = _build_multipart_body(
            "file", filename, "application/pdf", _build_pdf_bytes(pages)
        )
        status_code, _, data = asyncio.run(
            _asgi_request(
                "POST",
                "/api/documents/upload",
                raw_body=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": content_type,
                },
            )
        )
        self.assertEqual(status_code, 201)
        return data["document"]["id"]

    def test_ask_followup_citations_conversations_and_ownership(self) -> None:
        token_a = self._register_and_login("Alice", "alice@example.com")
        token_b = self._register_and_login("Bob", "bob@example.com")

        doc_a1 = self._upload_pdf(
            token_a,
            "q4_report.pdf",
            [["Point 1: Operating costs dropped. Point 2: Revenue grew 25 percent."]],
        )
        doc_b1 = self._upload_pdf(
            token_b,
            "bob_private.pdf",
            [["Bob private banana revenue plan."]],
        )

        # 1. Ask question without conversation_id -> creates conversation, returns citations
        ask1_status, _, ask1 = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={
                    "question": "What happened to revenue?",
                    "document_ids": [doc_a1],
                },
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(ask1_status, 200)
        conv_id = ask1["conversation_id"]
        self.assertEqual(ask1["answer"], "Revenue grew by 25% in Q4.")
        self.assertEqual(len(ask1["citations"]), 1)
        self.assertEqual(ask1["citations"][0]["document_id"], doc_a1)
        self.assertEqual(ask1["citations"][0]["source"], "q4_report.pdf")
        self.assertEqual(ask1["citations"][0]["page"], 1)
        self.assertTrue(ask1["citations"][0]["chunk_id"])

        # Prompt safety verification: untrusted data warning is in system message
        first_prompt_msgs = self.fake_chat_model.recorded_calls[0]
        self.assertIn("untrusted data", first_prompt_msgs[0].content.lower())

        # 2. Follow-up question reuses conversation_id and passes recent history
        ask2_status, _, ask2 = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={
                    "question": "Explain the second point.",
                    "conversation_id": conv_id,
                },
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(ask2_status, 200)
        self.assertEqual(ask2["conversation_id"], conv_id)
        second_prompt_msgs = self.fake_chat_model.recorded_calls[1]
        history_contents = [m.content for m in second_prompt_msgs]
        self.assertIn("What happened to revenue?", history_contents)
        self.assertIn("Revenue grew by 25% in Q4.", history_contents)

        # 3. Conversation listing & detail retrieval
        list_a_status, _, list_a = asyncio.run(
            _asgi_request(
                "GET",
                "/api/chat/conversations",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(list_a_status, 200)
        self.assertEqual(list_a["total"], 1)

        list_b_status, _, list_b = asyncio.run(
            _asgi_request(
                "GET",
                "/api/chat/conversations",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(list_b_status, 200)
        self.assertEqual(list_b["total"], 0)

        detail_status, _, detail = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/chat/conversations/{conv_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(detail_status, 200)
        self.assertEqual(len(detail["messages"]), 4)
        self.assertEqual(detail["messages"][1]["citations"][0]["document_id"], doc_a1)

        # 4. Ownership enforcement: User B cannot read, continue, or delete User A's conversation
        b_get_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/chat/conversations/{conv_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(b_get_status, 403)

        b_ask_conv_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "Steal context?", "conversation_id": conv_id},
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(b_ask_conv_status, 403)

        b_del_status, _, _ = asyncio.run(
            _asgi_request(
                "DELETE",
                f"/api/chat/conversations/{conv_id}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(b_del_status, 403)

        # User A cannot query User B's document_id
        a_query_b_doc_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "Show Bob doc", "document_ids": [doc_b1]},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(a_query_b_doc_status, 403)

        # 5. Delete conversation removes conversation and all its messages
        del_status, _, del_data = asyncio.run(
            _asgi_request(
                "DELETE",
                f"/api/chat/conversations/{conv_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(del_status, 200)
        self.assertEqual(del_data["conversation_id"], conv_id)
        self.assertEqual(len(self.fake_db["messages"].documents), 0)

        after_del_status, _, _ = asyncio.run(
            _asgi_request(
                "GET",
                f"/api/chat/conversations/{conv_id}",
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(after_del_status, 404)

    def test_error_handling_validation_and_gemini_failure(self) -> None:
        token = self._register_and_login("Carol", "carol@example.com")
        doc_id = self._upload_pdf(token, "doc.pdf", [["Revenue summary text."]])

        # Empty question
        empty_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "   "},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(empty_status, 422)

        # Invalid / missing document ID
        bad_doc_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "Hi?", "document_ids": ["not-an-object-id"]},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(bad_doc_status, 404)

        # Invalid conversation ID
        bad_conv_status, _, _ = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "Hi?", "conversation_id": "invalid-conv-id"},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(bad_conv_status, 404)

        # Gemini LLM error returns 502 safely without exposing secrets
        class _FailingLLMService(LLMService):
            def get_chat_model(self) -> BaseChatModel:
                raise LLMServiceError("Language model service is not configured.")

        app.dependency_overrides[get_llm_service] = lambda: _FailingLLMService(
            api_key=""
        )
        fail_status, _, fail_data = asyncio.run(
            _asgi_request(
                "POST",
                "/api/chat/ask",
                json_body={"question": "Revenue?", "document_ids": [doc_id]},
                headers={"Authorization": f"Bearer {token}"},
            )
        )
        self.assertEqual(fail_status, 502)
        self.assertIn("not configured", fail_data["detail"])


@unittest.skipUnless(
    bool((os.getenv("MONGODB_URI") or settings.MONGODB_URI) and (os.getenv("GOOGLE_API_KEY") or settings.GOOGLE_API_KEY)),
    "MONGODB_URI and GOOGLE_API_KEY are required for live Gemini + MongoDB RAG integration test.",
)
class LiveGeminiRAGIntegrationTestCase(unittest.TestCase):
    """Live end-to-end RAG test with real Gemini Embeddings, Gemini Chat, ChromaDB, and MongoDB Atlas."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_live_rag_"))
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

    def test_live_gemini_upload_ask_followup_and_no_answer(self) -> None:
        async def _run() -> None:
            manager = MongoDBManager()
            await manager.connect()
            try:
                assert manager.database is not None
                pdf_service = PDFService(upload_dir=self.temp_dir / "uploads")
                embed_service = EmbeddingService()
                vector_service = VectorStoreService(
                    persist_directory=self.temp_dir / "chroma",
                    collection_name="documind_live_rag_collection",
                    embedding_function=embed_service.get_embedding_function(),
                )
                llm_service = LLMService()

                app.dependency_overrides[get_database] = lambda: manager.database
                app.dependency_overrides[get_pdf_service] = lambda: pdf_service
                app.dependency_overrides[get_embedding_service] = lambda: embed_service
                app.dependency_overrides[get_vector_store_service] = lambda: vector_service
                app.dependency_overrides[get_llm_service] = lambda: llm_service

                email = f"live_rag_{secrets.token_hex(4)}@example.com"
                password = "LiveRagPassword123!"
                reg_status, _, _ = await _asgi_request(
                    "POST",
                    "/api/auth/register",
                    json_body={"name": "Live RAG User", "email": email, "password": password},
                )
                self.assertEqual(reg_status, 201)

                login_status, _, login_data = await _asgi_request(
                    "POST",
                    "/api/auth/login",
                    json_body={"email": email, "password": password},
                )
                self.assertEqual(login_status, 200)
                token = login_data["access_token"]

                pdf_bytes = _build_pdf_bytes(
                    [
                        [
                            "DocuMind Project Overview.",
                            "First milestone: FastAPI and MongoDB Atlas authentication.",
                            "Second milestone: ChromaDB vector indexing with Gemini embeddings.",
                        ]
                    ]
                )
                body, content_type = _build_multipart_body(
                    "file", "milestones.pdf", "application/pdf", pdf_bytes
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

                ask_status, _, ask_data = await _asgi_request(
                    "POST",
                    "/api/chat/ask",
                    json_body={
                        "question": "What are the milestones listed in the document?",
                        "document_ids": [doc_id],
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(ask_status, 200)
                self.assertIn("ChromaDB", ask_data["answer"])
                self.assertGreaterEqual(len(ask_data["citations"]), 1)
                self.assertEqual(ask_data["citations"][0]["document_id"], doc_id)
                self.assertEqual(ask_data["citations"][0]["page"], 1)

                conv_id = ask_data["conversation_id"]
                followup_status, _, followup_data = await _asgi_request(
                    "POST",
                    "/api/chat/ask",
                    json_body={
                        "question": "Explain the second milestone briefly.",
                        "conversation_id": conv_id,
                        "document_ids": [doc_id],
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(followup_status, 200)
                self.assertTrue(len(followup_data["answer"]) > 0)

                del_conv_status, _, _ = await _asgi_request(
                    "DELETE",
                    f"/api/chat/conversations/{conv_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(del_conv_status, 200)

                del_doc_status, _, _ = await _asgi_request(
                    "DELETE",
                    f"/api/documents/{doc_id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(del_doc_status, 200)
            finally:
                if manager.database is not None:
                    await manager.database.drop_collection("messages")
                    await manager.database.drop_collection("conversations")
                    await manager.database.drop_collection("documents")
                    await manager.database.drop_collection("users")
                await manager.close()

        asyncio.run(_run())
