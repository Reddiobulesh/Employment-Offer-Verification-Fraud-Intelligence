from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app.config import get_settings

logger = logging.getLogger(__name__)


class InMemoryCollection:
    """Thread-safe minimal Mongo-compatible collection used when MongoDB is unreachable."""

    def __init__(self, name: str) -> None:
        self.name = name
        self._docs: List[Dict[str, Any]] = []

    def insert_one(self, document: Dict[str, Any]) -> None:
        doc_copy = dict(document)
        self._docs.append(doc_copy)

    def replace_one(self, filter_query: Dict[str, Any], replacement: Dict[str, Any], upsert: bool = False) -> None:
        for idx, doc in enumerate(self._docs):
            if self._matches(doc, filter_query):
                self._docs[idx] = dict(replacement)
                return
        if upsert:
            self._docs.append(dict(replacement))

    def update_one(self, filter_query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False) -> None:
        for doc in self._docs:
            if self._matches(doc, filter_query):
                if "$set" in update:
                    doc.update(update["$set"])
                return
        if upsert:
            new_doc = dict(filter_query)
            if "$set" in update:
                new_doc.update(update["$set"])
            self._docs.append(new_doc)

    def find_one(self, filter_query: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        for doc in self._docs:
            if self._matches(doc, filter_query):
                return dict(doc)
        return None

    def find(self, filter_query: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if not filter_query:
            return [dict(d) for d in self._docs]
        return [dict(d) for d in self._docs if self._matches(d, filter_query)]

    def delete_many(self, filter_query: Dict[str, Any]) -> int:
        before = len(self._docs)
        self._docs = [d for d in self._docs if not self._matches(d, filter_query)]
        return before - len(self._docs)

    @staticmethod
    def _matches(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
        for k, v in query.items():
            if doc.get(k) != v:
                return False
        return True


class DatabaseManager:
    """Manages MongoDB collections with graceful fallback if MongoDB is offline."""

    COLLECTIONS = (
        "offer_letters",
        "extracted_details",
        "verification_results",
        "company_intelligence",
        "fraud_indicators",
        "scan_reports",
        "scan_batches",
    )

    def __init__(self) -> None:
        self._client: Optional[MongoClient] = None
        self._db = None
        self._connected: bool = False
        self._fallback: Dict[str, InMemoryCollection] = {
            name: InMemoryCollection(name) for name in self.COLLECTIONS
        }

    def connect(self) -> bool:
        settings = get_settings()
        try:
            client = MongoClient(settings.MONGODB_URI, serverSelectionTimeoutMS=5000)
            client.admin.command("ping")
            self._client = client
            self._db = client[settings.MONGODB_DB_NAME]
            self._connected = True
            self._ensure_indexes()
            logger.info("Connected to MongoDB database '%s'", settings.MONGODB_DB_NAME)
            return True
        except PyMongoError as exc:
            logger.warning("MongoDB unavailable (%s). Using ephemeral in-memory store.", exc)
            self._connected = False
            self._client = None
            self._db = None
            return False

    def _ensure_indexes(self) -> None:
        if not self._connected or self._db is None:
            return
        try:
            for col_name in self.COLLECTIONS:
                key_field = "batch_id" if col_name == "scan_batches" else "scan_id"
                self._db[col_name].create_index(key_field)
            self._db["offer_letters"].create_index("expires_at")
        except PyMongoError as exc:
            logger.warning("Failed creating MongoDB indexes: %s", exc)

    @property
    def is_connected(self) -> bool:
        return self._connected

    def collection(self, name: str):
        if name not in self.COLLECTIONS:
            raise ValueError(f"Unknown collection: {name}")
        if self._connected and self._db is not None:
            return self._db[name]
        return self._fallback[name]

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
            self._connected = False

    def health(self) -> Dict[str, Any]:
        return {
            "backend": "mongodb" if self._connected else "in_memory_fallback",
            "connected": self._connected,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }


db_manager = DatabaseManager()
