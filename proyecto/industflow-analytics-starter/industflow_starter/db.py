"""Shared Mongo connection helper used by every example script."""
from __future__ import annotations

import os
from threading import Lock
from pymongo import MongoClient
from pymongo.database import Database

from .config import get_settings


_CLIENTS: dict[str, MongoClient] = {}
_CLIENTS_LOCK = Lock()


def get_client(uri: str) -> MongoClient:
    with _CLIENTS_LOCK:
        if uri not in _CLIENTS:
            _CLIENTS[uri] = MongoClient(
                uri, serverSelectionTimeoutMS=get_settings().mongo_timeout_ms
            )
        return _CLIENTS[uri]


def get_db(uri: str | None = None) -> Database:
    """Return the target database. URI must include a DB name."""
    settings = get_settings()
    uri = uri or settings.mongo_uri
    client = get_client(uri)
    db = client.get_default_database()
    if db is None:
        raise SystemExit("MONGO_URI must include a database name, e.g. .../mip")
    return db


def close_clients() -> None:
    with _CLIENTS_LOCK:
        for client in _CLIENTS.values():
            client.close()
        _CLIENTS.clear()


def classify_database(db_name: str) -> str:
    prefix = get_settings().writable_database_prefix
    return "analytics_writable" if db_name.startswith(prefix) else "source_read_only"


def require_analytics_write(db: Database, operation: str) -> None:
    if classify_database(db.name) != "analytics_writable":
        raise RuntimeError(
            f"{operation} requires a writable analytics database named "
            f"{get_settings().writable_database_prefix}*. Active database: {db.name}"
        )


def require_explicit_source_import(db: Database, confirmed: bool) -> None:
    if classify_database(db.name) == "source_read_only" and not confirmed:
        raise RuntimeError(
            f"Importing into protected source database {db.name} requires "
            "--confirm-source-write"
        )


def describe_write_policy(db: Database) -> dict[str, object]:
    role = classify_database(db.name)
    return {
        "databaseRole": role,
        "writesAllowed": role == "analytics_writable",
        "sourceDatabaseProtected": True,
        "writableDatabasePrefix": get_settings().writable_database_prefix,
    }


def can_write_analytics(db: Database) -> bool:
    """Return whether operational services may persist into this database."""
    return classify_database(db.name) == "analytics_writable"


def get_source_db() -> Database:
    """Return the separately configured read-only production source database."""
    settings = get_settings()
    if not settings.source_mongo_uri:
        raise RuntimeError("MIP_SOURCE_MONGO_URI is not configured")
    if settings.source_mongo_uri == settings.mongo_uri:
        raise RuntimeError("Production source and analytics database must be separated")
    return get_db(settings.source_mongo_uri)


# The export collapses dotted Mongo names to underscored filenames:
#   platform.products.steps  ->  platform_products_steps.jsonl
# We import each as `<basename>` (everything after `platform_` becomes the
# Mongo collection name, with underscores -> dots).
COLLECTIONS = [
    "platform.products",
    "platform.products.steps",
    "platform.products.defect_history",
    "platform.workshifts",
    "platform.lines",
    "platform.stations",
    "platform.defectcode",
]


def file_for_collection(data_dir: str, cname: str) -> str:
    return os.path.join(data_dir, cname.replace(".", "_") + ".jsonl")


def coll(db: Database, dotted_name: str):
    """Get a collection by its dotted name, e.g. 'products.steps'.

    The export uses 'platform.<x>' names; on the import side we strip the
    'platform.' prefix to match what the receiver typically expects.
    """
    return db[dotted_name.removeprefix("platform.")]
