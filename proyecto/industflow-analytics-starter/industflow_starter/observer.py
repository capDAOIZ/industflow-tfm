"""Persistent observer that turns analytics tool signals into findings."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol
from uuid import uuid4

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .analytics import ToolResult, run_tool
from .config import get_settings
from .db import can_write_analytics, require_analytics_write


RUNS_COLLECTION = "_mip_observer_runs"
FINDINGS_COLLECTION = "_mip_findings"
CHECKPOINTS_COLLECTION = "_mip_observer_checkpoints"
OBSERVER_NAME = "production_intelligence_v1"


@dataclass(frozen=True)
class SourceSnapshot:
    token: str
    window_start: datetime
    window_end: datetime
    watermarks: dict[str, datetime]
    change_watermarks: dict[str, datetime]
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FindingCandidate:
    finding_type: str
    title: str
    severity: str
    priority: float
    impact: float
    confidence: float
    subject: Any
    summary: str
    evidence: dict[str, Any]
    limitations: list[str]


@dataclass(frozen=True)
class ObserverResult:
    run_id: str | None
    status: str
    source_token: str
    tool_runs: int
    candidates: int
    new_findings: int
    repeated_findings: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProductionDataSource(Protocol):
    def snapshot(self) -> SourceSnapshot:
        """Return a stable token and analytical window for current source data."""


class MongoProductionDataSource:
    """Current data-source implementation; replaceable by CDC/Change Streams later."""

    SOURCES = {
        "products": ("createdAt", "modifiedAt"),
        "products.steps": ("createdAt", "modifiedAt"),
        "workshifts": ("startedAt", "modifiedAt"),
        "operator_events": ("startedAt", "startedAt"),
        "operator_interventions": ("occurredAt", "occurredAt"),
    }

    def __init__(self, db: Database):
        self.db = db

    def snapshot(self) -> SourceSnapshot:
        watermarks: dict[str, datetime] = {}
        counts: dict[str, int] = {}
        minimums: list[datetime] = []
        change_watermarks: dict[str, datetime] = {}
        for collection, (event_field, change_field) in self.SOURCES.items():
            rows = list(self.db[collection].aggregate([
                {"$match": {"deleted": False}},
                {"$group": {
                    "_id": None,
                    "minimum": {"$min": f"${event_field}"},
                    "maximum": {"$max": f"${event_field}"},
                    "changed": {"$max": f"${change_field}"},
                    "count": {"$sum": 1},
                }},
            ]))
            if not rows or rows[0]["maximum"] is None:
                continue
            row = rows[0]
            minimums.append(row["minimum"])
            watermarks[collection] = row["maximum"]
            change_watermarks[collection] = row["changed"]
            counts[collection] = row["count"]
        if not watermarks:
            raise RuntimeError("No production data available for observation")
        payload = {
            "watermarks": {key: value.isoformat() for key, value in watermarks.items()},
            "changeWatermarks": {
                key: value.isoformat() for key, value in change_watermarks.items()
            },
            "counts": counts,
        }
        token = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return SourceSnapshot(
            token=token,
            window_start=min(minimums),
            window_end=max(watermarks.values()) + timedelta(microseconds=1),
            watermarks=watermarks,
            change_watermarks=change_watermarks,
            counts=counts,
        )


OBSERVATION_PLAN = [
    ("production_loss_ranking", {"dimension": "defect_code", "limit": 20}),
    ("shift_performance", {"limit": 20}),
    ("step_failure_ranking", {"dimension": "step_station", "limit": 20}),
    ("step_rework_rate", {"dimension": "step_station", "min_samples": 50, "limit": 20}),
    ("cycle_time_anomalies", {"dimension": "step_station", "min_samples": 50, "limit": 20}),
    ("operator_station_comparison", {"limit": 20}),
    ("intervention_follow_up", {"limit": 20}),
]


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _fingerprint(candidate: FindingCandidate) -> str:
    identity = {
        "finding_type": candidate.finding_type,
        "subject": _jsonable(candidate.subject),
    }
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, ensure_ascii=True).encode("utf-8")
    ).hexdigest()


def _severity(priority: float) -> str:
    if priority >= 0.8:
        return "critical"
    if priority >= 0.55:
        return "high"
    if priority >= 0.3:
        return "medium"
    return "low"


def _candidate(
    finding_type: str,
    title: str,
    impact: float,
    confidence: float,
    subject: Any,
    summary: str,
    result: ToolResult,
    row: dict[str, Any],
) -> FindingCandidate:
    priority = round(min(1.0, impact * confidence), 6)
    return FindingCandidate(
        finding_type=finding_type,
        title=title,
        severity=_severity(priority),
        priority=priority,
        impact=round(impact, 6),
        confidence=round(confidence, 6),
        subject=subject,
        summary=summary,
        evidence={
            "tool": result.tool,
            "parameters": _jsonable(result.parameters),
            "row": _jsonable(row),
            "source": result.evidence,
        },
        limitations=result.warnings,
    )


def candidates_from_result(result: ToolResult) -> list[FindingCandidate]:
    candidates: list[FindingCandidate] = []
    for row in result.rows:
        if result.tool == "production_loss_ranking":
            share = float(row["shareOfLoss"])
            count = int(row["lossCount"])
            if share >= 0.15 and count >= 10:
                candidates.append(_candidate(
                    "loss_concentration",
                    "Production loss is concentrated",
                    min(1.0, share * 2),
                    min(1.0, count / 50),
                    row["key"],
                    f"{row['key']} accounts for {share:.1%} of completed NOK products.",
                    result,
                    row,
                ))
        elif result.tool == "shift_performance":
            fulfillment = float(row["creatingFulfillment"])
            if fulfillment < 0.8:
                gap = max(0, int(row["expectedCreatingOutput"]) - int(row["created"]))
                candidates.append(_candidate(
                    "low_shift_fulfillment",
                    "Observed shift is below expected creating output",
                    min(1.0, (1 - fulfillment) + gap / 100),
                    0.9,
                    {
                        "lineId": row["lineId"],
                        "startedAt": row["startedAt"],
                        "shiftNumber": row["shiftNumber"],
                    },
                    f"Creating fulfillment is {fulfillment:.1%}, with an output gap of {gap}.",
                    result,
                    row,
                ))
        elif result.tool == "step_failure_ranking":
            failed = int(row["failedSteps"])
            if failed >= 10:
                candidates.append(_candidate(
                    "step_failure_concentration",
                    "Step failures are concentrated",
                    min(1.0, failed / 50),
                    min(1.0, failed / 20),
                    row["key"],
                    f"The step group contains {failed} completed NOK step instances.",
                    result,
                    row,
                ))
        elif result.tool == "step_rework_rate":
            rate = float(row["reworkRate"])
            samples = int(row["steps"])
            if rate >= 0.2 and samples >= 50:
                candidates.append(_candidate(
                    "high_rework_signal",
                    "Repeated attempts are concentrated",
                    min(1.0, rate * 2),
                    min(1.0, samples / 200),
                    row["key"],
                    f"Repeated attempts occurred on {rate:.1%} of {samples} step instances.",
                    result,
                    row,
                ))
        elif result.tool == "cycle_time_anomalies":
            ratio = float(row["tailRatio"])
            samples = int(row["samples"])
            if ratio >= 10 and samples >= 50:
                candidates.append(_candidate(
                    "cycle_time_long_tail",
                    "Cycle time has an unstable long tail",
                    min(1.0, ratio / 100),
                    min(1.0, samples / 200),
                    row["key"],
                    f"p95 cycle time is {ratio:.1f}x the median across {samples} samples.",
                    result,
                    row,
                ))
        elif result.tool == "operator_station_comparison":
            if not row.get("sufficientEvidence"):
                continue
            classification = row.get("classification")
            cycle_ratio = float(row.get("cycleRatio", 1))
            retry_delta = float(row.get("retryDelta", 0))
            impact = min(1.0, max(cycle_ratio - 1, retry_delta, .15) * 2)
            finding_type = (
                "station_context_issue" if classification == "station_wide"
                else "shift_context_issue" if classification == "shift_wide"
                else "possible_operator_support_opportunity"
            )
            candidates.append(_candidate(
                finding_type,
                "A workforce context is worth operational review",
                impact,
                min(1.0, float(row.get("samples", 0)) / 100),
                {
                    "operatorId": row.get("operatorId"),
                    "station": row.get("stationId"),
                    "step": row.get("stepName"),
                },
                (
                    f"{classification} signal across {row.get('samples', 0)} comparable "
                    "synthetic operations; operational validation is required."
                ),
                result,
                row,
            ))
        elif result.tool == "intervention_follow_up":
            outcome = row.get("outcome")
            if outcome in {"improved", "unchanged", "worsened"}:
                candidates.append(_candidate(
                    "intervention_improvement" if outcome == "improved"
                    else "intervention_needs_follow_up",
                    "A workforce support intervention has a measurable follow-up",
                    min(1.0, abs(float(row.get("retryRateDelta", 0))) * 3 + .2),
                    .9 if row.get("sufficientEvidence") else .3,
                    {
                        "operatorId": row.get("operatorId"),
                        "station": row.get("stationId"),
                        "step": row.get("stepName"),
                        "interventionId": row.get("interventionId"),
                    },
                    f"Comparable before-after outcome is {outcome}.",
                    result,
                    row,
                ))
    return candidates


class Observer:
    def __init__(self, db: Database, source: ProductionDataSource | None = None):
        self.db = db
        self.source = source or MongoProductionDataSource(db)
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        self.db[RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])
        self.db[FINDINGS_COLLECTION].create_index(
            [("observer", ASCENDING), ("fingerprint", ASCENDING)],
            unique=True,
        )
        self.db[FINDINGS_COLLECTION].create_index([("priority", DESCENDING)])
        self.db[CHECKPOINTS_COLLECTION].create_index([("observer", ASCENDING)], unique=True)

    def run_once(self, force: bool = False) -> ObserverResult:
        require_analytics_write(self.db, "observer run")
        snapshot = self.source.snapshot()
        checkpoint = self.db[CHECKPOINTS_COLLECTION].find_one({"observer": OBSERVER_NAME})
        if checkpoint and checkpoint.get("sourceToken") == snapshot.token and not force:
            return ObserverResult(None, "no_changes", snapshot.token, 0, 0, 0, 0)

        run_id = str(uuid4())
        started_at = datetime.now(timezone.utc)
        self.db[RUNS_COLLECTION].insert_one({
            "_id": run_id,
            "observer": OBSERVER_NAME,
            "status": "running",
            "startedAt": started_at,
            "source": snapshot.to_dict(),
            "forced": force,
        })

        tool_results: list[ToolResult] = []
        candidates: list[FindingCandidate] = []
        try:
            analysis_start = max(
                snapshot.window_start,
                snapshot.window_end
                - timedelta(microseconds=1)
                - timedelta(days=get_settings().observer_lookback_days),
            )
            for name, base_params in OBSERVATION_PLAN:
                params = {
                    **base_params,
                    "start": analysis_start,
                    "end": snapshot.window_end,
                }
                result = run_tool(self.db, name, params)
                tool_results.append(result)
                candidates.extend(candidates_from_result(result))

            new_findings = 0
            repeated_findings = 0
            now = datetime.now(timezone.utc)
            for candidate in sorted(candidates, key=lambda item: item.priority, reverse=True):
                fingerprint = _fingerprint(candidate)
                document = {
                    "observer": OBSERVER_NAME,
                    "fingerprint": fingerprint,
                    **_jsonable(asdict(candidate)),
                    "sourceToken": snapshot.token,
                    "lastRunId": run_id,
                    "lastSeenAt": now,
                }
                result = self.db[FINDINGS_COLLECTION].update_one(
                    {"observer": OBSERVER_NAME, "fingerprint": fingerprint},
                    {
                        "$set": document,
                        "$setOnInsert": {
                            "firstRunId": run_id,
                            "firstSeenAt": now,
                            "status": "open",
                        },
                        "$inc": {"seenCount": 1},
                    },
                    upsert=True,
                )
                novelty = 1.0 if result.upserted_id is not None else 0.5
                adjusted_priority = round(
                    candidate.impact * candidate.confidence * novelty, 6
                )
                self.db[FINDINGS_COLLECTION].update_one(
                    {"observer": OBSERVER_NAME, "fingerprint": fingerprint},
                    {"$set": {
                        "novelty": novelty,
                        "priority": adjusted_priority,
                        "severity": _severity(adjusted_priority),
                    }},
                )
                if result.upserted_id is not None:
                    new_findings += 1
                else:
                    repeated_findings += 1

            completed_at = datetime.now(timezone.utc)
            self.db[RUNS_COLLECTION].update_one(
                {"_id": run_id},
                {"$set": {
                    "status": "completed",
                    "completedAt": completed_at,
                    "toolRuns": [
                        {
                            "tool": result.tool,
                            "parameters": _jsonable(result.parameters),
                            "rows": len(result.rows),
                            "warnings": result.warnings,
                        }
                        for result in tool_results
                    ],
                    "candidates": len(candidates),
                    "newFindings": new_findings,
                    "repeatedFindings": repeated_findings,
                }},
            )
            self.db[CHECKPOINTS_COLLECTION].update_one(
                {"observer": OBSERVER_NAME},
                {"$set": {
                    "observer": OBSERVER_NAME,
                    "sourceToken": snapshot.token,
                    "source": snapshot.to_dict(),
                    "lastRunId": run_id,
                    "updatedAt": completed_at,
                }},
                upsert=True,
            )
            # Incidents are reconstructible operational memory derived from findings.
            from .incidents import IncidentService
            IncidentService(self.db).rebuild()
            return ObserverResult(
                run_id,
                "completed",
                snapshot.token,
                len(tool_results),
                len(candidates),
                new_findings,
                repeated_findings,
            )
        except Exception as exc:
            self.db[RUNS_COLLECTION].update_one(
                {"_id": run_id},
                {"$set": {
                    "status": "failed",
                    "completedAt": datetime.now(timezone.utc),
                    "error": str(exc),
                }},
            )
            raise

    def run_loop(self, interval_seconds: int, max_cycles: int | None = None) -> list[ObserverResult]:
        if interval_seconds < 1:
            raise ValueError("interval_seconds must be at least 1")
        if max_cycles is not None and max_cycles < 1:
            raise ValueError("max_cycles must be at least 1")
        results: list[ObserverResult] = []
        cycles = 0
        while max_cycles is None or cycles < max_cycles:
            try:
                results.append(self.run_once())
            except Exception:
                latest = self.db[RUNS_COLLECTION].find_one(
                    {"observer": OBSERVER_NAME},
                    sort=[("startedAt", DESCENDING)],
                ) or {}
                results.append(ObserverResult(
                    latest.get("_id"),
                    "failed",
                    latest.get("source", {}).get("token", ""),
                    0,
                    0,
                    0,
                    0,
                ))
            cycles += 1
            if max_cycles is None or cycles < max_cycles:
                time.sleep(interval_seconds)
        return results

    def list_findings(self, limit: int = 20, status: str = "open") -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        query = {"observer": OBSERVER_NAME}
        if status != "all":
            query["status"] = status
        return list(
            self.db[FINDINGS_COLLECTION]
            .find(query, {"_id": 0})
            .sort([("priority", DESCENDING), ("lastSeenAt", DESCENDING)])
            .limit(limit)
        )

    def get_finding(self, fingerprint: str) -> dict[str, Any]:
        """Return one complete finding by its stable fingerprint."""
        finding = self.db[FINDINGS_COLLECTION].find_one(
            {"observer": OBSERVER_NAME, "fingerprint": fingerprint},
            {"_id": 0},
        )
        if not finding:
            raise ValueError(f"unknown finding fingerprint: {fingerprint}")
        return finding

    def status(self) -> dict[str, Any]:
        checkpoint = self.db[CHECKPOINTS_COLLECTION].find_one(
            {"observer": OBSERVER_NAME}, {"_id": 0}
        )
        latest_run = self.db[RUNS_COLLECTION].find_one(
            {"observer": OBSERVER_NAME}, {"_id": 0}, sort=[("startedAt", DESCENDING)]
        )
        return {
            "observer": OBSERVER_NAME,
            "checkpoint": checkpoint,
            "latestRun": latest_run,
            "openFindings": self.db[FINDINGS_COLLECTION].count_documents({
                "observer": OBSERVER_NAME,
                "status": "open",
            }),
        }
