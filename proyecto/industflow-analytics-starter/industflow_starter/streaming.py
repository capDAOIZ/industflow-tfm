"""Idempotent incremental ingestion and continuous operational orchestration."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4

from bson import ObjectId
from bson.json_util import loads as bson_loads
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .config import get_settings
from .db import require_analytics_write
from .operational_logging import event as log_event
from .observer import Observer
from .workforce import EVENTS_COLLECTION as WORKFORCE_EVENTS_COLLECTION
from .workforce import (
    INTERVENTIONS_COLLECTION,
    PROFILES_COLLECTION,
    ensure_demo_database,
    validate_synthetic,
)


EVENTS_COLLECTION = "_mip_stream_events"
CHECKPOINTS_COLLECTION = "_mip_stream_checkpoints"
RUNS_COLLECTION = "_mip_stream_runs"
DEAD_LETTERS_COLLECTION = "_mip_stream_dead_letters"
STREAM_CONTRACT_VERSION = "incremental_event_v1"
ALLOWED_COLLECTIONS = {
    "products",
    "products.steps",
    "products.defect_history",
    "workshifts",
    "lines",
    "stations",
    "defectcode",
    PROFILES_COLLECTION,
    WORKFORCE_EVENTS_COLLECTION,
    INTERVENTIONS_COLLECTION,
}
ALLOWED_OPERATIONS = {"upsert", "delete"}
IMPACTED_TOOLS = {
    "products": {"production_loss_ranking", "production_output"},
    "products.steps": {
        "step_failure_ranking", "step_rework_rate", "cycle_time_anomalies",
        "first_pass_yield",
    },
    "workshifts": {"shift_performance", "downtime_proxy"},
    "products.defect_history": set(),
    "lines": {"shift_performance"},
    "stations": {
        "production_loss_ranking", "step_failure_ranking",
        "step_rework_rate", "cycle_time_anomalies",
    },
    "defectcode": {"production_loss_ranking"},
    PROFILES_COLLECTION: set(),
    WORKFORCE_EVENTS_COLLECTION: {
        "operator_context_performance", "operator_station_comparison",
        "intervention_follow_up",
    },
    INTERVENTIONS_COLLECTION: {"intervention_follow_up"},
}


@dataclass(frozen=True)
class StreamResult:
    run_id: str
    status: str
    received: int
    applied: int
    duplicates: int
    deferred: int
    failed: int
    observer_status: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _event_id(event: dict[str, Any]) -> str:
    supplied = event.get("event_id")
    if supplied:
        return str(supplied)
    payload = {
        "source": event.get("source"),
        "partition": event.get("partition"),
        "sequence": event.get("sequence"),
        "collection": event.get("collection"),
        "operation": event.get("operation"),
        "document": event.get("document"),
    }
    return hashlib.sha256(
        json.dumps(payload, default=str, sort_keys=True).encode("utf-8")
    ).hexdigest()


def validate_event(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("event must be an object")
    collection = raw.get("collection")
    operation = raw.get("operation")
    if collection not in ALLOWED_COLLECTIONS:
        raise ValueError(f"collection is not allowed: {collection}")
    if operation not in ALLOWED_OPERATIONS:
        raise ValueError(f"operation must be one of {sorted(ALLOWED_OPERATIONS)}")
    source = str(raw.get("source") or "default")
    partition = str(raw.get("partition") or "0")
    try:
        sequence = int(raw["sequence"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("sequence must be an integer") from exc
    if sequence < 1:
        raise ValueError("sequence must be at least 1")
    document = raw.get("document")
    if not isinstance(document, dict) or "_id" not in document:
        raise ValueError("document must be an object containing _id")
    return {
        "eventId": _event_id(raw),
        "contractVersion": STREAM_CONTRACT_VERSION,
        "source": source,
        "partition": partition,
        "sequence": sequence,
        "collection": collection,
        "operation": operation,
        "document": document,
        "occurredAt": raw.get("occurred_at") or raw.get("occurredAt") or _utc_now(),
    }


def load_jsonl_events(path: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                events.append(bson_loads(line))
            except Exception as exc:
                raise ValueError(f"invalid JSONL event at line {line_number}: {exc}") from exc
    return events


class IncrementalIngestor:
    def __init__(self, db: Database):
        require_analytics_write(db, "incremental ingestion")
        self.db = db
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        self.db[EVENTS_COLLECTION].create_index([("eventId", ASCENDING)], unique=True)
        self.db[EVENTS_COLLECTION].create_index([("receivedAt", DESCENDING)])
        self.db[CHECKPOINTS_COLLECTION].create_index(
            [("source", ASCENDING), ("partition", ASCENDING)], unique=True
        )
        self.db[RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])
        self.db[DEAD_LETTERS_COLLECTION].create_index([("failedAt", DESCENDING)])

    def process(
        self,
        raw_events: Iterable[dict[str, Any]],
        trigger_observer: bool = True,
    ) -> StreamResult:
        run_id = str(uuid4())
        logger = logging.getLogger(__name__)
        log_event(logger, "stream_run_started", database=self.db.name, run_id=run_id)
        started_at = _utc_now()
        raw_list = list(raw_events)
        self.db[RUNS_COLLECTION].insert_one({
            "_id": run_id,
            "status": "running",
            "startedAt": started_at,
            "received": len(raw_list),
        })
        applied = duplicates = deferred = failed = 0
        affected_tools: set[str] = set()
        valid_events: list[dict[str, Any]] = []
        for raw in raw_list:
            try:
                valid_events.append(validate_event(raw))
            except Exception as exc:
                failed += 1
                self._dead_letter(run_id, raw, str(exc), 1)
        valid_events.sort(key=lambda event: (
            event["source"], event["partition"], event["sequence"]
        ))
        for event in valid_events:
            outcome = self._process_one(run_id, event)
            if outcome == "applied":
                applied += 1
                affected_tools.update(IMPACTED_TOOLS[event["collection"]])
            elif outcome == "duplicate":
                duplicates += 1
            elif outcome == "deferred":
                deferred += 1
            else:
                failed += 1

        observer_status = None
        observer_error = None
        if applied and trigger_observer:
            try:
                observer_status = Observer(self.db).run_once().status
            except Exception as exc:
                observer_status = "failed"
                observer_error = str(exc)
                failed += 1
        completed_at = _utc_now()
        status = "completed" if failed == 0 and deferred == 0 else "completed_with_errors"
        self.db[RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
            "status": status,
            "completedAt": completed_at,
            "applied": applied,
            "duplicates": duplicates,
            "deferred": deferred,
            "failed": failed,
            "observerStatus": observer_status,
            "observerError": observer_error,
            "affectedTools": sorted(affected_tools),
        }})
        log_event(logger, "stream_run_completed", database=self.db.name, run_id=run_id,
                  applied=applied, failed=failed, affected_tools=",".join(sorted(affected_tools)))
        return StreamResult(
            run_id, status, len(raw_list), applied, duplicates, deferred, failed,
            observer_status,
        )

    def _process_one(self, run_id: str, event: dict[str, Any]) -> str:
        existing = self.db[EVENTS_COLLECTION].find_one({"eventId": event["eventId"]})
        if existing and existing.get("status") == "applied":
            return "duplicate"
        checkpoint = self.db[CHECKPOINTS_COLLECTION].find_one({
            "source": event["source"],
            "partition": event["partition"],
        }) or {}
        last_sequence = int(checkpoint.get("sequence", 0))
        if event["sequence"] <= last_sequence:
            if existing and existing.get("status") in {"deferred", "failed"}:
                self.db[EVENTS_COLLECTION].update_one(
                    {"eventId": event["eventId"]},
                    {"$set": {
                        "status": "duplicate",
                        "error": None,
                        "processedAt": _utc_now(),
                    }},
                )
            return "duplicate"
        if event["sequence"] > last_sequence + 1:
            self._record_event(run_id, event, "deferred", f"sequence gap after {last_sequence}")
            return "deferred"
        attempts = int(existing.get("attempts", 0)) + 1 if existing else 1
        try:
            self._apply(event)
            self._record_event(run_id, event, "applied", None, attempts)
            self.db[CHECKPOINTS_COLLECTION].update_one(
                {"source": event["source"], "partition": event["partition"]},
                {"$set": {
                    "source": event["source"],
                    "partition": event["partition"],
                    "sequence": event["sequence"],
                    "lastEventId": event["eventId"],
                    "updatedAt": _utc_now(),
                }},
                upsert=True,
            )
            return "applied"
        except Exception as exc:
            self._record_event(run_id, event, "failed", str(exc), attempts)
            if attempts >= get_settings().stream_max_retries:
                self._dead_letter(run_id, event, str(exc), attempts)
                self.db[EVENTS_COLLECTION].update_one(
                    {"eventId": event["eventId"]},
                    {"$set": {"status": "dead_lettered"}},
                )
            return "failed"

    def _apply(self, event: dict[str, Any]) -> None:
        target = self.db[event["collection"]]
        document = event["document"]
        workforce_contracts = {
            PROFILES_COLLECTION: "workforce_profile_v1",
            WORKFORCE_EVENTS_COLLECTION: "operator_context_event_v1",
            INTERVENTIONS_COLLECTION: "operator_intervention_v1",
        }
        if event["collection"] in workforce_contracts:
            ensure_demo_database(self.db)
            validate_synthetic(document, workforce_contracts[event["collection"]])
        if event["operation"] == "upsert":
            target.replace_one({"_id": document["_id"]}, document, upsert=True)
        else:
            target.update_one(
                {"_id": document["_id"]},
                {"$set": {"deleted": True, "modifiedAt": _utc_now()}},
                upsert=False,
            )

    def _record_event(
        self,
        run_id: str,
        event: dict[str, Any],
        status: str,
        error: str | None,
        attempts: int = 0,
    ) -> None:
        self.db[EVENTS_COLLECTION].update_one(
            {"eventId": event["eventId"]},
            {"$set": {
                **event,
                "runId": run_id,
                "status": status,
                "error": error,
                "attempts": attempts,
                "receivedAt": _utc_now(),
            }},
            upsert=True,
        )

    def _dead_letter(
        self, run_id: str, event: dict[str, Any], error: str, attempts: int
    ) -> None:
        log_event(
            logging.getLogger(__name__), "stream_dead_letter", run_id=run_id,
            collection=event.get("collection", "invalid"), attempts=attempts,
            error_type=error.split(":", 1)[0][:80],
        )
        self.db[DEAD_LETTERS_COLLECTION].update_one(
            {"eventId": _event_id(event)},
            {"$set": {
                "eventId": _event_id(event),
                "runId": run_id,
                "event": event,
                "error": error,
                "attempts": attempts,
                "failedAt": _utc_now(),
            }},
            upsert=True,
        )

    def retry(self, trigger_observer: bool = True) -> StreamResult:
        retryable = list(self.db[EVENTS_COLLECTION].find(
            {"status": {"$in": ["deferred", "failed"]}},
            {"_id": 0, "contractVersion": 0, "runId": 0,
             "status": 0, "error": 0, "attempts": 0, "receivedAt": 0},
        ))
        raw_events = [{
            "event_id": event.pop("eventId"),
            **event,
        } for event in retryable]
        return self.process(raw_events, trigger_observer=trigger_observer)

    def status(self) -> dict[str, Any]:
        settings = get_settings()
        latest_run = self.db[RUNS_COLLECTION].find_one(
            {}, {"_id": 0}, sort=[("startedAt", DESCENDING)]
        )
        return {
            "contractVersion": STREAM_CONTRACT_VERSION,
            "analyticsDatabase": self.db.name,
            "sourceConfigured": bool(settings.source_mongo_uri),
            "sourceSeparated": bool(
                settings.source_mongo_uri and settings.source_mongo_uri != settings.mongo_uri
            ),
            "latestRun": latest_run,
            "appliedEvents": self.db[EVENTS_COLLECTION].count_documents({"status": "applied"}),
            "pendingEvents": self.db[EVENTS_COLLECTION].count_documents({
                "status": {"$in": ["deferred", "failed"]}
            }),
            "deadLetters": self.db[DEAD_LETTERS_COLLECTION].count_documents({}),
            "checkpoints": list(self.db[CHECKPOINTS_COLLECTION].find({}, {"_id": 0})),
        }

    def run_directory_loop(
        self,
        directory: Path,
        interval_seconds: int | None = None,
        max_cycles: int | None = None,
    ) -> list[StreamResult]:
        interval = interval_seconds or get_settings().stream_poll_seconds
        if interval < 1:
            raise ValueError("interval_seconds must be at least 1")
        processed_dir = directory / "processed"
        failed_dir = directory / "failed"
        processed_dir.mkdir(parents=True, exist_ok=True)
        failed_dir.mkdir(parents=True, exist_ok=True)
        results: list[StreamResult] = []
        cycles = 0
        while max_cycles is None or cycles < max_cycles:
            for path in sorted(directory.glob("*.jsonl")):
                try:
                    raw_events = load_jsonl_events(path)
                except Exception as exc:
                    raw_events = [{
                        "event_id": hashlib.sha256(
                            path.name.encode("utf-8") + b"\0" + path.read_bytes()
                        ).hexdigest(),
                        "source": "directory",
                        "partition": path.name,
                        "error": str(exc),
                    }]
                result = self.process(raw_events)
                results.append(result)
                target_dir = (
                    processed_dir
                    if result.failed == 0 and result.deferred == 0
                    else failed_dir
                )
                path.replace(target_dir / path.name)
            cycles += 1
            if max_cycles is None or cycles < max_cycles:
                time.sleep(interval)
        return results
