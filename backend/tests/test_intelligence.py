"""Phase 5 tests: summarization, caching, multi-doc Q&A, comparison, suggestions, export."""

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

from bson import ObjectId
from chromadb.api.shared_system_client import SharedSystemClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from pymongo.errors import DuplicateKeyError

from app.api.deps import (
    get_embedding_service,
    get_llm_service,
    get_pdf_service,
    get_vector_store_service,
)
from app.core.config import settings
from app.database import MongoDBManager, get_database
from app.main import app
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.pdf_service import PDFService
from app.services.summarization_service import build_page_batches, summarize_document
from app.services.vector_store_service import VectorStoreService


class _KeywordEmbeddings(Embeddings):
    _VOCAB = ("policy", "budget", "remote", "deadline", "security", "compliance")

    def _encode(self, text: str) -> list[float]:
        lower = text.lower()
        return [float(lower.count(term) + 0.05) for term in self._VOCAB]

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


class _ScriptedChatModel(BaseChatModel):
    """Fake LangChain BaseChatModel supporting dynamic handler or scripted responses."""

    handler: Any = None
    _calls: list[list[BaseMessage]] = PrivateAttr(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted-phase5-chat"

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
        text = self.handler(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


class _FakeLLMService(LLMService):
    def __init__(self, model: BaseChatModel) -> None:
        super().__init__(api_key="test-fake-key", model_name="gemini-3.5-flash")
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
        upsert: bool = False,
    ) -> None:
        updates = update_doc.get("$set", {})
        for doc in self.documents:
            if _matches_filter(doc, filter_query):
                doc.update(updates)
                return
        if upsert:
            new_doc = {**filter_query, **updates}
            if "_id" not in new_doc:
                new_doc["_id"] = ObjectId()
            self.documents.append(new_doc)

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
            "document_summaries": _FakeAsyncCollection(),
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


async def _asgi_request_raw(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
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

    clean_path, _, query_str = path.partition("?")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": clean_path,
        "raw_path": clean_path.encode("ascii"),
        "query_string": query_str.encode("ascii"),
        "headers": req_headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent_body = False
    done_event = asyncio.Event()

    async def receive() -> dict[str, Any]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await done_event.wait()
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

    try:
        await app(scope, receive, send)
    finally:
        done_event.set()
    return status_code, response_headers, b"".join(chunks)


def _request_json(
    method: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], Any]:
    status_code, resp_headers, raw = asyncio.run(
        _asgi_request_raw(
            method,
            path,
            json_body=json_body,
            raw_body=raw_body,
            headers=headers,
        )
    )
    parsed = json.loads(raw.decode("utf-8")) if raw else None
    return status_code, resp_headers, parsed


class Phase5IntelligenceTests(unittest.TestCase):
    """Comprehensive tests for Phase 5 summarization, comparison, suggestions, and exports."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_p5_test_"))
        self.fake_db = _FakeAsyncDatabase()
        self.pdf_service = PDFService(
            upload_dir=self.temp_dir / "uploads",
            chunk_size=400,
            chunk_overlap=50,
        )
        self.embed_service = _DeterministicEmbeddingService()
        self.vector_service = VectorStoreService(
            persist_directory=self.temp_dir / "chroma",
            collection_name="documind_p5_collection",
            embedding_function=self.embed_service.get_embedding_function(),
        )
        self.chat_model = _ScriptedChatModel(handler=self._default_llm_handler)
        self.llm_service = _FakeLLMService(self.chat_model)

        self._orig_secret = settings.JWT_SECRET_KEY
        settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)

        app.dependency_overrides[get_database] = lambda: self.fake_db
        app.dependency_overrides[get_pdf_service] = lambda: self.pdf_service
        app.dependency_overrides[get_embedding_service] = lambda: self.embed_service
        app.dependency_overrides[get_vector_store_service] = lambda: self.vector_service
        app.dependency_overrides[get_llm_service] = lambda: self.llm_service

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.JWT_SECRET_KEY = self._orig_secret
        SharedSystemClient.clear_system_cache()
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @staticmethod
    def _default_llm_handler(messages: list[BaseMessage]) -> str:
        system_text = str(messages[0].content)
        human_text = str(messages[-1].content)

        if "Batch " in human_text and "summarizing one portion" in system_text:
            return json.dumps(
                {
                    "full_summary": "Batch summary covering extracted pages.",
                    "key_points": ["Batch key point grounded in text."],
                    "section_summaries": [
                        {
                            "title": "Batch Section",
                            "summary": "Covers this batch's content.",
                            "pages": [1],
                        }
                    ],
                }
            )

        if "synthesizing partial summaries" in system_text:
            return json.dumps(
                {
                    "full_summary": "Unified hierarchical summary across all document batches.",
                    "key_points": [
                        "Unified point 1 from batch summaries.",
                        "Unified point 2 covering final pages.",
                    ],
                    "section_summaries": [
                        {
                            "title": "Overview & Policy",
                            "summary": "Synthesized overview across pages.",
                            "pages": [1, 2, 3],
                        }
                    ],
                }
            )

        if "precise document summarization assistant" in system_text:
            return json.dumps(
                {
                    "full_summary": "This policy document outlines remote work eligibility and security compliance rules.",
                    "key_points": [
                        "Employees may work remotely 3 days per week.",
                        "MFA and VPN are mandatory for all remote access.",
                    ],
                    "section_summaries": [
                        {
                            "title": "Remote Work Policy",
                            "summary": "Defines hybrid schedule limits.",
                            "pages": [1],
                        },
                        {
                            "title": "Security Compliance",
                            "summary": "Requires MFA and VPN on company laptops.",
                            "pages": [2, 99],  # 99 should be sanitized out!
                        },
                    ],
                }
            )

        if "multi-document comparison assistant" in system_text:
            # Extract real chunk_ids present in prompt excerpts
            import re

            chunk_ids = re.findall(r"\[chunk_id:\s*([^\s|\]]+)", human_text)
            c1 = chunk_ids[0] if len(chunk_ids) > 0 else "missing"
            c2 = chunk_ids[1] if len(chunk_ids) > 1 else c1
            return json.dumps(
                {
                    "summary": "Both documents address remote work and budget limits, with differing allowances.",
                    "common_topics": [
                        {
                            "title": "Remote Work Governance",
                            "details": "Both policies define remote work rules and security controls.",
                            "supporting_chunk_ids": [c1, c2, "hallucinated_chunk_id"],
                        }
                    ],
                    "key_differences": [
                        {
                            "title": "Remote Days Allowed",
                            "details": "Policy 2025 allows 3 days, whereas Policy 2026 allows 2 days.",
                            "supporting_chunk_ids": [c1, c2],
                        }
                    ],
                    "conflicting_statements": [
                        {
                            "title": "Equipment Stipend Conflict",
                            "details": "Policy 2025 sets stipend at 500 USD; Policy 2026 sets 800 USD.",
                            "supporting_chunk_ids": [c1, c2],
                        }
                    ],
                    "insufficient_evidence_notes": [
                        "Travel reimbursement rates were not detailed in both documents."
                    ],
                }
            )

        if "exploratory questions" in system_text:
            return json.dumps(
                {
                    "questions": [
                        "How many remote work days per week are permitted under the policy?",
                        "What security controls are mandatory for remote laptop access?",
                        "What is the annual home-office equipment stipend amount?",
                        "Extra question beyond limit?",
                    ]
                }
            )

        return "Policy 2025 permits 3 remote days and 500 USD stipend, whereas Policy 2026 permits 2 remote days and 800 USD stipend."

    def _register_and_login(self, name: str, email: str) -> tuple[str, str]:
        password = "StrongPassword123!"
        _, _, reg_data = _request_json(
            "POST",
            "/api/auth/register",
            json_body={"name": name, "email": email, "password": password},
        )
        _, _, login_data = _request_json(
            "POST",
            "/api/auth/login",
            json_body={"email": email, "password": password},
        )
        return login_data["access_token"], reg_data["user"]["id"]

    def _upload_pdf(self, token: str, filename: str, pages: list[list[str]]) -> str:
        body, content_type = _build_multipart_body(
            "file", filename, "application/pdf", _build_pdf_bytes(pages)
        )
        status_code, _, data = _request_json(
            "POST",
            "/api/documents/upload",
            raw_body=body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": content_type,
            },
        )
        self.assertEqual(status_code, 201)
        return data["document"]["id"]

    def test_summarization_caching_and_export_flow(self) -> None:
        token_a, _ = self._register_and_login("Alice", "alice@example.com")
        token_b, _ = self._register_and_login("Bob", "bob@example.com")

        doc_id = self._upload_pdf(
            token_a,
            "remote_policy.pdf",
            [
                ["Page 1: Employees may work remotely up to 3 days per week."],
                ["Page 2: Security compliance requires MFA and VPN on all devices."],
            ],
        )

        # GET /summary before generation -> 404
        missing_sum_status, _, _ = _request_json(
            "GET",
            f"/api/documents/{doc_id}/summary",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(missing_sum_status, 404)

        # First POST /summarize -> calls LLM, caches in MongoDB
        sum1_status, _, sum1 = _request_json(
            "POST",
            f"/api/documents/{doc_id}/summarize",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(sum1_status, 200)
        self.assertFalse(sum1["cached"])
        self.assertEqual(sum1["strategy"], "single_pass")
        self.assertEqual(sum1["total_pages"], 2)
        self.assertEqual(len(sum1["key_points"]), 2)
        self.assertEqual(sum1["section_summaries"][1]["pages"], [2])  # 99 clamped out!
        calls_after_first = len(self.chat_model.recorded_calls)
        self.assertEqual(calls_after_first, 1)

        # Second POST /summarize -> returns cached without LLM call
        sum2_status, _, sum2 = _request_json(
            "POST",
            f"/api/documents/{doc_id}/summarize",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(sum2_status, 200)
        self.assertTrue(sum2["cached"])
        self.assertEqual(len(self.chat_model.recorded_calls), calls_after_first)

        # GET /summary -> returns cached
        get_sum_status, _, get_sum = _request_json(
            "GET",
            f"/api/documents/{doc_id}/summary",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(get_sum_status, 200)
        self.assertTrue(get_sum["cached"])

        # Ownership enforcement for summary & export
        b_sum_status, _, _ = _request_json(
            "GET",
            f"/api/documents/{doc_id}/summary",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(b_sum_status, 403)

        b_export_status, _, _ = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/documents/{doc_id}/export-summary",
                json_body={"format": "pdf"},
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(b_export_status, 403)

        # TXT summary export
        txt_status, txt_headers, txt_bytes = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/documents/{doc_id}/export-summary",
                json_body={"format": "txt"},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(txt_status, 200)
        self.assertIn("documind_summary_remote_policy.txt", txt_headers["content-disposition"])
        txt_content = txt_bytes.decode("utf-8")
        self.assertIn("FULL SUMMARY", txt_content)
        self.assertIn("Employees may work remotely 3 days per week.", txt_content)

        # PDF summary export -> valid readable PDF
        pdf_status, pdf_headers, pdf_bytes = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/documents/{doc_id}/export-summary",
                json_body={"format": "pdf"},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(pdf_status, 200)
        self.assertIn("documind_summary_remote_policy.pdf", pdf_headers["content-disposition"])
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        reader = PdfReader(io.BytesIO(pdf_bytes))
        extracted_pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self.assertIn("remote work eligibility", extracted_pdf_text)

    def test_large_document_map_reduce_summarization(self) -> None:
        token, _ = self._register_and_login("LargeUser", "large@example.com")
        pages_text = [
            [f"Page {i}: " + ("Detailed compliance specification. " * 25)]
            for i in range(1, 6)
        ]
        doc_id = self._upload_pdf(token, "large_manual.pdf", pages_text)

        # Verify page batching splits without truncating any page
        pages = [
            Document(page_content=lines[0], metadata={"page": idx + 1})
            for idx, lines in enumerate(pages_text)
        ]
        batches = build_page_batches(pages, max_chars_per_batch=1200)
        self.assertGreaterEqual(len(batches), 3)
        joined_batches = "\n".join(batches)
        for i in range(1, 6):
            self.assertIn(f"[Page {i}]", joined_batches)

        result = asyncio.run(
            summarize_document(
                db=self.fake_db,
                user_id=self.fake_db["documents"].documents[0]["user_id"],
                document_id=doc_id,
                pdf_service=self.pdf_service,
                vector_store_service=self.vector_service,
                llm_service=self.llm_service,
                group_char_limit=1200,
            )
        )
        self.assertEqual(result.strategy, "map_reduce")
        self.assertEqual(result.total_pages, 5)
        self.assertIn("hierarchical summary", result.full_summary.lower())
        # Multiple map calls + at least 1 reduce call
        self.assertGreaterEqual(len(self.chat_model.recorded_calls), 4)

    def test_multidoc_qa_comparison_suggestions_and_conversation_export(self) -> None:
        token_a, _ = self._register_and_login("Alice", "alice2@example.com")
        token_b, _ = self._register_and_login("Bob", "bob2@example.com")

        doc_2025 = self._upload_pdf(
            token_a,
            "policy_2025.pdf",
            [["Policy 2025: Remote work allowed 3 days/week. Budget stipend is 500 USD."]],
        )
        doc_2026 = self._upload_pdf(
            token_a,
            "policy_2026.pdf",
            [["Policy 2026: Remote work allowed 2 days/week. Budget stipend is 800 USD."]],
        )
        doc_bob = self._upload_pdf(
            token_b,
            "bob_doc.pdf",
            [["Bob confidential budget document."]],
        )

        # Multi-document Q&A returns citations from BOTH selected documents
        ask_status, _, ask_data = _request_json(
            "POST",
            "/api/chat/ask",
            json_body={
                "question": "What are the remote work and budget policies?",
                "document_ids": [doc_2025, doc_2026],
            },
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(ask_status, 200)
        cited_doc_ids = {c["document_id"] for c in ask_data["citations"]}
        self.assertEqual(cited_doc_ids, {doc_2025, doc_2026})
        conv_id = ask_data["conversation_id"]

        # Document comparison
        cmp_status, _, cmp_data = _request_json(
            "POST",
            "/api/documents/compare",
            json_body={
                "document_ids": [doc_2025, doc_2026],
                "focus_topic": "remote work and budget",
            },
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(cmp_status, 200)
        self.assertEqual(len(cmp_data["compared_documents"]), 2)
        self.assertEqual(len(cmp_data["common_topics"]), 1)
        self.assertEqual(len(cmp_data["key_differences"]), 1)
        self.assertEqual(len(cmp_data["conflicting_statements"]), 1)
        # Hallucinated chunk_id must be filtered out; only real citations remain
        topic_citations = cmp_data["common_topics"][0]["citations"]
        self.assertTrue(all(c["document_id"] in {doc_2025, doc_2026} for c in topic_citations))
        self.assertFalse(any(c["chunk_id"] == "hallucinated_chunk_id" for c in topic_citations))

        # Comparison validation & ownership protection
        too_few_status, _, _ = _request_json(
            "POST",
            "/api/documents/compare",
            json_body={"document_ids": [doc_2025, doc_2025]},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(too_few_status, 422)

        cross_cmp_status, _, _ = _request_json(
            "POST",
            "/api/documents/compare",
            json_body={"document_ids": [doc_2025, doc_bob]},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(cross_cmp_status, 403)

        # Suggested questions
        sug_status, _, sug_data = _request_json(
            "GET",
            f"/api/documents/{doc_2025}/suggested-questions?limit=3",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(sug_status, 200)
        self.assertEqual(len(sug_data["questions"]), 3)
        self.assertEqual(sug_data["document_id"], doc_2025)

        b_sug_status, _, _ = _request_json(
            "GET",
            f"/api/documents/{doc_2025}/suggested-questions?limit=3",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(b_sug_status, 403)

        # Conversation export (TXT and PDF + ownership)
        b_conv_exp_status, _, _ = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/chat/conversations/{conv_id}/export",
                json_body={"format": "txt"},
                headers={"Authorization": f"Bearer {token_b}"},
            )
        )
        self.assertEqual(b_conv_exp_status, 403)

        conv_txt_status, conv_txt_headers, conv_txt_bytes = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/chat/conversations/{conv_id}/export",
                json_body={"format": "txt"},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(conv_txt_status, 200)
        self.assertIn(".txt", conv_txt_headers["content-disposition"])
        conv_txt = conv_txt_bytes.decode("utf-8")
        self.assertIn("What are the remote work and budget policies?", conv_txt)
        self.assertIn("policy_2025.pdf", conv_txt)
        self.assertIn("Citations:", conv_txt)

        conv_pdf_status, conv_pdf_headers, conv_pdf_bytes = asyncio.run(
            _asgi_request_raw(
                "POST",
                f"/api/chat/conversations/{conv_id}/export",
                json_body={"format": "pdf"},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        )
        self.assertEqual(conv_pdf_status, 200)
        self.assertIn(".pdf", conv_pdf_headers["content-disposition"])
        self.assertTrue(conv_pdf_bytes.startswith(b"%PDF-"))
        conv_reader = PdfReader(io.BytesIO(conv_pdf_bytes))
        conv_pdf_text = "\n".join(p.extract_text() or "" for p in conv_reader.pages)
        self.assertIn("policy_2025.pdf", conv_pdf_text)


@unittest.skipUnless(
    bool(
        (os.getenv("MONGODB_URI") or settings.MONGODB_URI)
        and (os.getenv("GOOGLE_API_KEY") or settings.GOOGLE_API_KEY)
    ),
    "MONGODB_URI and GOOGLE_API_KEY required for live Phase 5 integration test.",
)
class LivePhase5IntegrationTestCase(unittest.TestCase):
    """Live integration test for summarization, comparison, suggestions, and export."""

    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="documind_live_p5_"))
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

    def test_live_summarize_compare_suggest_and_export(self) -> None:
        async def _run() -> None:
            manager = MongoDBManager()
            await manager.connect()
            try:
                assert manager.database is not None
                pdf_service = PDFService(upload_dir=self.temp_dir / "uploads")
                embed_service = EmbeddingService()
                vector_service = VectorStoreService(
                    persist_directory=self.temp_dir / "chroma",
                    collection_name="documind_live_p5_collection",
                    embedding_function=embed_service.get_embedding_function(),
                )
                llm_service = LLMService()

                app.dependency_overrides[get_database] = lambda: manager.database
                app.dependency_overrides[get_pdf_service] = lambda: pdf_service
                app.dependency_overrides[get_embedding_service] = lambda: embed_service
                app.dependency_overrides[get_vector_store_service] = lambda: vector_service
                app.dependency_overrides[get_llm_service] = lambda: llm_service

                email = f"live_p5_{secrets.token_hex(4)}@example.com"
                password = "LiveP5Password123!"
                await _asgi_request_raw(
                    "POST",
                    "/api/auth/register",
                    json_body={"name": "Live P5", "email": email, "password": password},
                )
                _, _, login_raw = await _asgi_request_raw(
                    "POST",
                    "/api/auth/login",
                    json_body={"email": email, "password": password},
                )
                token = json.loads(login_raw.decode("utf-8"))["access_token"]

                body1, ct1 = _build_multipart_body(
                    "file",
                    "plan_a.pdf",
                    "application/pdf",
                    _build_pdf_bytes(
                        [["Plan A sets cloud budget at 10000 USD and uses FastAPI."]]
                    ),
                )
                up1_status, _, up1_raw = await _asgi_request_raw(
                    "POST",
                    "/api/documents/upload",
                    raw_body=body1,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": ct1},
                )
                self.assertEqual(up1_status, 201)
                doc1 = json.loads(up1_raw.decode("utf-8"))["document"]["id"]

                body2, ct2 = _build_multipart_body(
                    "file",
                    "plan_b.pdf",
                    "application/pdf",
                    _build_pdf_bytes(
                        [["Plan B sets cloud budget at 15000 USD and uses FastAPI."]]
                    ),
                )
                up2_status, _, up2_raw = await _asgi_request_raw(
                    "POST",
                    "/api/documents/upload",
                    raw_body=body2,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": ct2},
                )
                self.assertEqual(up2_status, 201)
                doc2 = json.loads(up2_raw.decode("utf-8"))["document"]["id"]

                sum_status, _, sum_raw = await _asgi_request_raw(
                    "POST",
                    f"/api/documents/{doc1}/summarize",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(sum_status, 200)
                sum_data = json.loads(sum_raw.decode("utf-8"))
                self.assertFalse(sum_data["cached"])
                self.assertTrue(len(sum_data["key_points"]) >= 1)

                cmp_status, _, cmp_raw = await _asgi_request_raw(
                    "POST",
                    "/api/documents/compare",
                    json_body={"document_ids": [doc1, doc2], "focus_topic": "cloud budget"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(cmp_status, 200)
                cmp_data = json.loads(cmp_raw.decode("utf-8"))
                self.assertEqual(len(cmp_data["compared_documents"]), 2)

                sug_status, _, sug_raw = await _asgi_request_raw(
                    "GET",
                    f"/api/documents/{doc1}/suggested-questions?limit=3",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(sug_status, 200)
                self.assertEqual(len(json.loads(sug_raw.decode("utf-8"))["questions"]), 3)

                exp_status, _, exp_bytes = await _asgi_request_raw(
                    "POST",
                    f"/api/documents/{doc1}/export-summary",
                    json_body={"format": "pdf"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(exp_status, 200)
                self.assertTrue(exp_bytes.startswith(b"%PDF-"))
            finally:
                if manager.database is not None:
                    await manager.database.drop_collection("document_summaries")
                    await manager.database.drop_collection("messages")
                    await manager.database.drop_collection("conversations")
                    await manager.database.drop_collection("documents")
                    await manager.database.drop_collection("users")
                await manager.close()

        asyncio.run(_run())
