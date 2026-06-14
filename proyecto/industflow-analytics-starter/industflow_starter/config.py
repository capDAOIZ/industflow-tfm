"""Central configuration loaded from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MONGO_URI = "mongodb://localhost:27017/mip"
DEFAULT_DATA_DIR = "data"
DEFAULT_EXPECTED_COUNTS = "config/expected_counts.json"


@dataclass(frozen=True)
class Settings:
    mongo_uri: str
    source_mongo_uri: str | None
    data_dir: Path
    expected_counts_path: Path
    mongo_timeout_ms: int
    query_timeout_ms: int
    observer_interval_seconds: int
    observer_lookback_days: int
    ollama_url: str
    ollama_model: str
    ollama_fallback_model: str
    ollama_timeout_seconds: int
    chat_max_tool_calls: int
    investigation_max_tool_calls: int
    chat_max_attempts: int
    chat_lease_seconds: int
    log_level: str
    writable_database_prefix: str
    stream_max_retries: int
    stream_poll_seconds: int


def get_settings() -> Settings:
    """Return application settings from the current process environment."""
    settings = Settings(
        mongo_uri=os.environ.get("MONGO_URI", DEFAULT_MONGO_URI),
        source_mongo_uri=os.environ.get("MIP_SOURCE_MONGO_URI") or None,
        data_dir=Path(os.environ.get("MIP_DATA_DIR", DEFAULT_DATA_DIR)),
        expected_counts_path=Path(
            os.environ.get("MIP_EXPECTED_COUNTS", DEFAULT_EXPECTED_COUNTS)
        ),
        mongo_timeout_ms=int(os.environ.get("MIP_MONGO_TIMEOUT_MS", "5000")),
        query_timeout_ms=int(os.environ.get("MIP_QUERY_TIMEOUT_MS", "120000")),
        observer_interval_seconds=int(
            os.environ.get("MIP_OBSERVER_INTERVAL_SECONDS", "300")
        ),
        observer_lookback_days=int(os.environ.get("MIP_OBSERVER_LOOKBACK_DAYS", "30")),
        ollama_url=os.environ.get("MIP_OLLAMA_URL", "http://localhost:11434"),
        ollama_model=os.environ.get("MIP_OLLAMA_MODEL", "qwen2.5:3b"),
        ollama_fallback_model=os.environ.get(
            "MIP_OLLAMA_FALLBACK_MODEL", "qwen2.5:1.5b"
        ),
        ollama_timeout_seconds=int(os.environ.get("MIP_OLLAMA_TIMEOUT_SECONDS", "120")),
        chat_max_tool_calls=int(os.environ.get("MIP_CHAT_MAX_TOOL_CALLS", "3")),
        investigation_max_tool_calls=int(os.environ.get("MIP_INVESTIGATION_MAX_TOOL_CALLS", "6")),
        chat_max_attempts=int(os.environ.get("MIP_CHAT_MAX_ATTEMPTS", "2")),
        chat_lease_seconds=int(os.environ.get("MIP_CHAT_LEASE_SECONDS", "90")),
        log_level=os.environ.get("MIP_LOG_LEVEL", "INFO").upper(),
        writable_database_prefix=os.environ.get("MIP_WRITABLE_DATABASE_PREFIX", "mip_demo"),
        stream_max_retries=int(os.environ.get("MIP_STREAM_MAX_RETRIES", "3")),
        stream_poll_seconds=int(os.environ.get("MIP_STREAM_POLL_SECONDS", "10")),
    )
    if not 1 <= settings.chat_max_tool_calls <= 3:
        raise ValueError("MIP_CHAT_MAX_TOOL_CALLS must be between 1 and 3")
    if not 1 <= settings.investigation_max_tool_calls <= 10:
        raise ValueError("MIP_INVESTIGATION_MAX_TOOL_CALLS must be between 1 and 10")
    if not 1 <= settings.chat_max_attempts <= 5:
        raise ValueError("MIP_CHAT_MAX_ATTEMPTS must be between 1 and 5")
    if settings.chat_lease_seconds < 10:
        raise ValueError("MIP_CHAT_LEASE_SECONDS must be at least 10")
    if not settings.writable_database_prefix:
        raise ValueError("MIP_WRITABLE_DATABASE_PREFIX cannot be empty")
    if settings.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("MIP_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or CRITICAL")
    return settings
