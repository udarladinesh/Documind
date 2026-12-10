"""Phase 2 authentication and MongoDB lifecycle tests."""

import asyncio
import json
import os
import secrets
import unittest
from datetime import timedelta
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.database import DatabaseConnectionError, MongoDBManager, get_database
from app.main import app
from app.utils.security import create_access_token


class _InsertOneResult:
    def __init__(self, inserted_id: ObjectId) -> None:
        self.inserted_id = inserted_id


class _FakeAsyncCollection:
    """In-memory async collection double mimicking PyMongo AsyncCollection."""

    def __init__(self) -> None:
        self.documents: list[dict[str, Any]] = []
        self.unique_fields: set[str] = {"email"}

    async def create_index(self, field: str, unique: bool = False) -> str:
        if unique:
            self.unique_fields.add(field)
        return f"{field}_1"

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.documents:
            if all(doc.get(key) == value for key, value in query.items()):
                return dict(doc)
        return None

    async def insert_one(self, document: dict[str, Any]) -> _InsertOneResult:
        for field in self.unique_fields:
            if field in document and any(
                existing.get(field) == document[field] for existing in self.documents
            ):
                raise DuplicateKeyError(f"Duplicate value for unique field '{field}'.")
        stored = dict(document)
        stored["_id"] = ObjectId()
        self.documents.append(stored)
        return _InsertOneResult(stored["_id"])


class _FakeAsyncDatabase:
    """In-memory async database double keyed by collection name."""

    def __init__(self) -> None:
        self._collections: dict[str, _FakeAsyncCollection] = {}

    def __getitem__(self, name: str) -> _FakeAsyncCollection:
        if name not in self._collections:
            self._collections[name] = _FakeAsyncCollection()
        return self._collections[name]


async def _asgi_request(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], Any]:
    """Send an in-process ASGI HTTP request to the FastAPI app."""
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    req_headers: list[tuple[bytes, bytes]] = [
        (b"host", b"testserver"),
        (b"content-length", str(len(raw_body)).encode("ascii")),
    ]
    if body is not None:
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
            return {"type": "http.request", "body": raw_body, "more_body": False}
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
    raw_response = b"".join(chunks).decode("utf-8")
    parsed = json.loads(raw_response) if raw_response else None
    return status_code, response_headers, parsed


class AuthAPITestCase(unittest.TestCase):
    """End-to-end API tests for Phase 1 health and Phase 2 auth endpoints."""

    def setUp(self) -> None:
        self.fake_db = _FakeAsyncDatabase()
        self._orig_secret = settings.JWT_SECRET_KEY
        settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)
        app.dependency_overrides[get_database] = lambda: self.fake_db

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        settings.JWT_SECRET_KEY = self._orig_secret

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], Any]:
        return asyncio.run(_asgi_request(method, path, body=body, headers=headers))

    def test_health_endpoint_preserved_and_cors_configured(self) -> None:
        status_code, headers, data = self._request(
            "GET",
            "/api/health",
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(
            headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )

    def test_register_hashes_password_normalizes_email_and_rejects_duplicate(self) -> None:
        raw_password = "StrongPassword123!"
        status_code, _, data = self._request(
            "POST",
            "/api/auth/register",
            body={
                "name": "  Ada Lovelace  ",
                "email": "  Ada.Lovelace@Example.COM ",
                "password": raw_password,
            },
        )
        self.assertEqual(status_code, 201)
        self.assertEqual(data["message"], "User registered successfully.")
        self.assertEqual(data["user"]["name"], "Ada Lovelace")
        self.assertEqual(data["user"]["email"], "ada.lovelace@example.com")
        self.assertNotIn("hashed_password", data["user"])
        self.assertNotIn("password", data["user"])

        stored_docs = self.fake_db["users"].documents
        self.assertEqual(len(stored_docs), 1)
        self.assertNotEqual(stored_docs[0]["hashed_password"], raw_password)
        self.assertTrue(stored_docs[0]["hashed_password"].startswith("$argon2id$"))

        dup_status, _, dup_data = self._request(
            "POST",
            "/api/auth/register",
            body={
                "name": "Ada Duplicate",
                "email": "ada.lovelace@example.com",
                "password": raw_password,
            },
        )
        self.assertEqual(dup_status, 409)
        self.assertIn("already exists", dup_data["detail"])

    def test_login_success_and_failure(self) -> None:
        password = "CorrectPassword123!"
        self._request(
            "POST",
            "/api/auth/register",
            body={
                "name": "Grace Hopper",
                "email": "grace@example.com",
                "password": password,
            },
        )

        ok_status, _, ok_data = self._request(
            "POST",
            "/api/auth/login",
            body={"email": "GRACE@EXAMPLE.COM", "password": password},
        )
        self.assertEqual(ok_status, 200)
        self.assertEqual(ok_data["token_type"], "bearer")
        self.assertTrue(ok_data["access_token"])

        bad_pw_status, _, bad_pw_data = self._request(
            "POST",
            "/api/auth/login",
            body={"email": "grace@example.com", "password": "WrongPassword!"},
        )
        self.assertEqual(bad_pw_status, 401)
        self.assertEqual(bad_pw_data["detail"], "Invalid email or password.")

        unknown_status, _, unknown_data = self._request(
            "POST",
            "/api/auth/login",
            body={"email": "nobody@example.com", "password": password},
        )
        self.assertEqual(unknown_status, 401)
        self.assertEqual(unknown_data["detail"], "Invalid email or password.")

    def test_me_requires_valid_non_expired_token(self) -> None:
        password = "ValidUserPass123!"
        _, _, reg_data = self._request(
            "POST",
            "/api/auth/register",
            body={
                "name": "Alan Turing",
                "email": "alan@example.com",
                "password": password,
            },
        )
        user_id = reg_data["user"]["id"]

        _, _, login_data = self._request(
            "POST",
            "/api/auth/login",
            body={"email": "alan@example.com", "password": password},
        )
        token = login_data["access_token"]

        me_status, _, me_data = self._request(
            "GET",
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(me_status, 200)
        self.assertEqual(me_data["id"], user_id)
        self.assertEqual(me_data["email"], "alan@example.com")
        self.assertNotIn("hashed_password", me_data)

        missing_status, _, _ = self._request("GET", "/api/auth/me")
        self.assertEqual(missing_status, 401)

        invalid_status, _, _ = self._request(
            "GET",
            "/api/auth/me",
            headers={"Authorization": "Bearer not-a-valid-jwt"},
        )
        self.assertEqual(invalid_status, 401)

        expired_token = create_access_token(
            subject=user_id,
            expires_delta=timedelta(minutes=-5),
        )
        expired_status, _, _ = self._request(
            "GET",
            "/api/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        self.assertEqual(expired_status, 401)

    def test_database_connection_error_when_uri_missing(self) -> None:
        orig_uri = settings.MONGODB_URI
        settings.MONGODB_URI = ""
        try:
            manager = MongoDBManager()
            with self.assertRaises(DatabaseConnectionError):
                asyncio.run(manager.connect())
        finally:
            settings.MONGODB_URI = orig_uri

    def test_auth_endpoints_return_503_when_db_unavailable(self) -> None:
        app.dependency_overrides.clear()
        status_code, _, data = self._request(
            "POST",
            "/api/auth/login",
            body={"email": "user@example.com", "password": "SomePassword123!"},
        )
        self.assertEqual(status_code, 503)
        self.assertEqual(data["detail"], "Database service is currently unavailable.")

    def test_get_database_lazy_reconnect_when_enabled(self) -> None:
        from app.database import db_manager

        orig_reconnect = db_manager._reconnect_enabled
        orig_db = db_manager.database
        orig_connect = db_manager.connect
        calls = 0

        async def _fake_connect() -> None:
            nonlocal calls
            calls += 1
            db_manager.database = self.fake_db  # type: ignore[assignment]

        db_manager._reconnect_enabled = True
        db_manager.database = None
        db_manager._last_reconnect_attempt = 0.0
        db_manager.connect = _fake_connect  # type: ignore[method-assign]
        try:
            resolved = asyncio.run(get_database())
            self.assertIs(resolved, self.fake_db)
            self.assertEqual(calls, 1)
        finally:
            db_manager.connect = orig_connect  # type: ignore[method-assign]
            db_manager.database = orig_db
            db_manager._reconnect_enabled = orig_reconnect
            db_manager._last_reconnect_attempt = 0.0


@unittest.skipUnless(
    bool(os.getenv("MONGODB_URI") or settings.MONGODB_URI),
    "MONGODB_URI is not configured; skipping live MongoDB Atlas integration test.",
)
class LiveMongoIntegrationTestCase(unittest.TestCase):
    """Live MongoDB Atlas test against a separate test database."""

    def test_live_mongo_connection_and_unique_index(self) -> None:
        orig_db = settings.MONGODB_DATABASE
        orig_secret = settings.JWT_SECRET_KEY
        settings.MONGODB_DATABASE = f"{orig_db}_test"
        if not settings.JWT_SECRET_KEY:
            settings.JWT_SECRET_KEY = secrets.token_urlsafe(32)
        manager = MongoDBManager()

        async def _run() -> None:
            try:
                await manager.connect()
                self.assertTrue(manager.is_connected())
                assert manager.database is not None
                indexes = await manager.database["users"].index_information()
                self.assertTrue(
                    any(
                        idx.get("unique") and idx.get("key") == [("email", 1)]
                        for idx in indexes.values()
                    )
                )
            finally:
                if manager.database is not None:
                    await manager.database.drop_collection("users")
                await manager.close()

        try:
            asyncio.run(_run())
        finally:
            settings.MONGODB_DATABASE = orig_db
            settings.JWT_SECRET_KEY = orig_secret
