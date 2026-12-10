"""Asynchronous MongoDB Atlas connection and lifecycle management."""

import asyncio
import logging
import time

import certifi
from fastapi import HTTPException, status
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import AutoReconnect, ConfigurationError, PyMongoError

from app.core.config import settings

logger = logging.getLogger(__name__)


class DatabaseConnectionError(Exception):
    """Raised when the MongoDB connection cannot be established or verified."""


class MongoDBManager:
    """Manages a reusable PyMongo AsyncClient and database handle."""

    def __init__(self) -> None:
        self.client: AsyncMongoClient | None = None
        self.database: AsyncDatabase | None = None
        self._reconnect_enabled: bool = False
        self._connect_lock: asyncio.Lock | None = None
        self._last_reconnect_attempt: float = 0.0

    def _get_lock(self) -> asyncio.Lock:
        if self._connect_lock is None:
            self._connect_lock = asyncio.Lock()
        return self._connect_lock

    async def ensure_connected(self, cooldown_seconds: float = 5.0) -> None:
        """Attempt lazy reconnection when startup connection failed and cooldown has elapsed."""
        if self.database is not None or not self._reconnect_enabled:
            return
        async with self._get_lock():
            if self.database is not None or not self._reconnect_enabled:
                return
            now = time.monotonic()
            if (
                self._last_reconnect_attempt > 0
                and (now - self._last_reconnect_attempt) < cooldown_seconds
            ):
                return
            self._last_reconnect_attempt = now
            await self.connect()

    async def connect(self) -> None:
        """Initialize the AsyncMongoClient, verify connectivity, and ensure indexes."""
        if not settings.MONGODB_URI.strip():
            raise DatabaseConnectionError("MONGODB_URI environment variable is not set.")

        client: AsyncMongoClient | None = None
        try:
            client_kwargs: dict[str, object] = {
                "serverSelectionTimeoutMS": 10000,
                "connectTimeoutMS": 10000,
            }
            uri_lower = settings.MONGODB_URI.lower()
            if (
                uri_lower.startswith("mongodb+srv://")
                or "tls=true" in uri_lower
                or "ssl=true" in uri_lower
            ):
                client_kwargs["tlsCAFile"] = certifi.where()

            last_error: AutoReconnect | None = None
            for attempt in range(3):
                client = AsyncMongoClient(settings.MONGODB_URI, **client_kwargs)
                try:
                    await client.admin.command("ping")
                    last_error = None
                    break
                except AutoReconnect as exc:
                    last_error = exc
                    await client.close()
                    client = None
                    if attempt < 2:
                        await asyncio.sleep(1.0)
            if last_error is not None or client is None:
                assert last_error is not None
                raise last_error

            database = client[settings.MONGODB_DATABASE]
            await database["users"].create_index("email", unique=True)
            await database["documents"].create_index([("user_id", 1), ("created_at", -1)])
            await database["conversations"].create_index(
                [("user_id", 1), ("updated_at", -1)]
            )
            await database["messages"].create_index(
                [("conversation_id", 1), ("created_at", 1)]
            )
            await database["messages"].create_index(
                [("user_id", 1), ("conversation_id", 1)]
            )
            await database["document_summaries"].create_index(
                [("user_id", 1), ("document_id", 1)],
                unique=True,
            )
        except (ConfigurationError, PyMongoError) as exc:
            if client is not None:
                await client.close()
            logger.error("MongoDB connection failed (%s).", type(exc).__name__)
            raise DatabaseConnectionError("Unable to connect to MongoDB.") from exc

        self.client = client
        self.database = database
        logger.info(
            "Connected to MongoDB database '%s'.",
            settings.MONGODB_DATABASE,
        )

    async def close(self) -> None:
        """Close the MongoDB async client if open."""
        if self.client is not None:
            await self.client.close()
            self.client = None
            self.database = None
            logger.info("MongoDB connection closed.")

    def is_connected(self) -> bool:
        """Return whether a database handle is currently initialized."""
        return self.database is not None


db_manager = MongoDBManager()


async def connect_to_mongo() -> None:
    """Connect to MongoDB during application startup."""
    db_manager._reconnect_enabled = True
    await db_manager.connect()


async def close_mongo_connection() -> None:
    """Close the MongoDB connection during application shutdown."""
    db_manager._reconnect_enabled = False
    await db_manager.close()


async def get_database() -> AsyncDatabase:
    """FastAPI dependency returning the active async MongoDB database."""
    if db_manager.database is None and db_manager._reconnect_enabled:
        try:
            await db_manager.ensure_connected()
        except DatabaseConnectionError:
            pass
    if db_manager.database is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database service is currently unavailable.",
        )
    return db_manager.database
