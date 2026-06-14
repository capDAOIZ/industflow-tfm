"""Auditable operational reports built from persisted findings and investigations."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database
from .action_plans import proposal_for_finding

from .analytics import list_tools
from .investigator import INVESTIGATIONS_COLLECTION, PROMPT_VERSION
from .observer import CHECKPOINTS_COLLECTION, FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable
from .incidents import INCIDENTS_COLLECTION
from .db import can_write_analytics, require_analytics_write


REPORTS_COLLECTION = "_mip_reports"
REPORT_RUNS_COLLECTION = "_mip_report_runs"
REPORT_VERSION = "operational_report_v1"
REPORT_TYPES = {"shift", "day", "period"}


@dataclass(frozen=True)
class ReportResult:
    report_id: str
    status: str
    report_type: str
    period_start: str
    period_end: str
    findings: int
    investigations: int
    recommendations: int
    integrity_hash: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_datetime(value: Any, name: str) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{name} must be ISO-8601") from exc
    else:
        raise ValueError(f"{name} must be ISO-8601")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _window(db: Database, report_type: str, start: Any = None, end: Any = None) -> tuple[datetime, datetime]:
    if report_type not in REPORT_TYPES:
        raise ValueError(f"report_type must be one of {sorted(REPORT_TYPES)}")
    parsed_start = _parse_datetime(start, "start")
    parsed_end = _parse_datetime(end, "end")
    checkpoint = db[CHECKPOINTS_COLLECTION].find_one({"observer": OBSERVER_NAME}) or {}
    source = checkpoint.get("source", {})
    inferred_end = source.get("window_end") or source.get("windowEnd")
    if inferred_end:
        inferred_end = _as_utc(inferred_end)
    else:
        inferred_end = datetime.now(timezone.utc)
    period_end = parsed_end or inferred_end
    if parsed_start:
        period_start = parsed_start
    elif report_type == "shift":
        period_start = period_end - timedelta(hours=8)
    elif report_type == "day":
        period_start = period_end.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        source_start = source.get("window_start") or source.get("windowStart")
        period_start = _as_utc(source_start) if source_start else period_end - timedelta(days=30)
    if period_end <= period_start:
        raise ValueError("end must be later than start")
    return period_start, period_end


def _evidence_overlaps(finding: dict[str, Any], start: datetime, end: datetime) -> bool:
    parameters = finding.get("evidence", {}).get("parameters", {})
    evidence_start = _parse_datetime(parameters.get("start"), "evidence.start")
    evidence_end = _parse_datetime(parameters.get("end"), "evidence.end")
    if not evidence_start or not evidence_end:
        return True
    return evidence_start < end and evidence_end > start


def _recommendation(finding: dict[str, Any], investigation: dict[str, Any] | None) -> dict[str, Any]:
    actions = {
        "loss_concentration": "Validate the leading loss category with product and station owners.",
        "low_shift_fulfillment": "Review the affected line and shift log before changing its production target.",
        "step_failure_concentration": "Inspect the affected step and station for recurring failure conditions.",
        "high_rework_signal": "Review repeated attempts and confirm whether they represent formal rework.",
        "cycle_time_long_tail": "Review the longest cycle instances and compare them with operator context.",
        "possible_operator_support_opportunity": "Validate the comparable context and consider whether operational support is useful.",
        "station_context_issue": "Inspect station-wide conditions before attributing the signal to any person.",
        "shift_context_issue": "Inspect shift-wide conditions before attributing the signal to any person.",
        "intervention_improvement": "Confirm whether the observed improvement persists in future comparable periods.",
        "intervention_needs_follow_up": "Review the support intervention and collect another comparable period.",
    }
    recommendation = {
        "action": actions[finding["finding_type"]],
        "classification": "investigation_action_not_automatic_decision",
        "priority": finding["priority"],
        "findingFingerprint": finding["fingerprint"],
        "investigationId": str(investigation["_id"]) if investigation else None,
        "rationale": finding["summary"],
        "requiredValidation": "A production owner must validate context before acting.",
    }
    try:
        recommendation["actionPlanProposal"] = proposal_for_finding(finding)
    except ValueError:
        recommendation["actionPlanProposal"] = None
    return recommendation


def _canonical_hash(payload: dict[str, Any]) -> str:
    def stable(value: Any) -> Any:
        if isinstance(value, datetime):
            normalized = _as_utc(value).replace(tzinfo=None)
            return normalized.isoformat()
        if isinstance(value, dict):
            return {str(key): stable(item) for key, item in value.items()}
        if isinstance(value, list):
            return [stable(item) for item in value]
        return _jsonable(value)

    encoded = json.dumps(
        stable(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _integrity_payload(document: dict[str, Any]) -> dict[str, Any]:
    payload = {
        key: document[key]
        for key in (
            "reportVersion", "reportType", "period", "sourceToken", "provenance",
            "summary", "findings", "investigations", "recommendations", "limitations",
        )
    }
    if "incidents" in document:
        payload["incidents"] = document["incidents"]
    return payload


class ReportGenerator:
    def __init__(self, db: Database):
        self.db = db
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        self.db[REPORTS_COLLECTION].create_index([("createdAt", DESCENDING)])
        self.db[REPORTS_COLLECTION].create_index(
            [("reportType", ASCENDING), ("period.start", ASCENDING), ("period.end", ASCENDING)],
            unique=True,
        )
        self.db[REPORT_RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])

    def generate(
        self,
        report_type: str,
        start: Any = None,
        end: Any = None,
        limit: int = 20,
        force: bool = False,
    ) -> ReportResult:
        require_analytics_write(self.db, "report generation")
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        period_start, period_end = _window(self.db, report_type, start, end)
        existing = self.db[REPORTS_COLLECTION].find_one({
            "reportType": report_type,
            "period.start": period_start,
            "period.end": period_end,
        })
        if existing and not force:
            return self._result(existing, "already_generated")

        run_id = str(uuid4())
        report_id = str(existing["_id"]) if existing else str(uuid4())
        started_at = datetime.now(timezone.utc)
        self.db[REPORT_RUNS_COLLECTION].insert_one({
            "_id": run_id,
            "status": "running",
            "startedAt": started_at,
            "reportId": report_id,
            "reportVersion": REPORT_VERSION,
        })
        try:
            candidates = list(self.db[FINDINGS_COLLECTION].find({
                "observer": OBSERVER_NAME,
                "status": "open",
            }).sort([("priority", DESCENDING), ("lastSeenAt", DESCENDING)]).limit(100))
            findings = [
                finding for finding in candidates
                if _evidence_overlaps(finding, period_start, period_end)
            ][:limit]
            snapshots: list[dict[str, Any]] = []
            investigations: list[dict[str, Any]] = []
            recommendations: list[dict[str, Any]] = []
            limitations = {
                "Evidence windows may overlap the report period without being exclusive to it.",
                "Recommendations require operational validation and are not automatic decisions.",
            }
            for finding in findings:
                investigation = self.db[INVESTIGATIONS_COLLECTION].find_one(
                    {"_id": finding.get("lastInvestigationId")}
                )
                if not investigation:
                    investigation = self.db[INVESTIGATIONS_COLLECTION].find_one(
                        {"findingFingerprint": finding["fingerprint"]},
                        sort=[("createdAt", DESCENDING)],
                    )
                investigation_history = list(self.db[INVESTIGATIONS_COLLECTION].find(
                    {"findingFingerprint": finding["fingerprint"]},
                    {"_id": 1, "sourceToken": 1, "createdAt": 1, "status": 1},
                ).sort("createdAt", DESCENDING).limit(20))
                related_findings = list(self.db[FINDINGS_COLLECTION].find(
                    {
                        "observer": OBSERVER_NAME,
                        "finding_type": finding["finding_type"],
                        "fingerprint": {"$ne": finding["fingerprint"]},
                    },
                    {"_id": 0, "fingerprint": 1, "subject": 1, "priority": 1},
                ).sort("priority", DESCENDING).limit(5))
                snapshots.append({
                    "fingerprint": finding["fingerprint"],
                    "type": finding["finding_type"],
                    "severity": finding["severity"],
                    "priority": finding["priority"],
                    "subject": _jsonable(finding.get("subject")),
                    "summary": finding["summary"],
                    "evidence": finding["evidence"],
                    "limitations": finding.get("limitations", []),
                    "history": {
                        "firstSeenAt": _jsonable(finding.get("firstSeenAt")),
                        "lastSeenAt": _jsonable(finding.get("lastSeenAt")),
                        "seenCount": finding.get("seenCount", 0),
                        "investigations": _jsonable(investigation_history),
                        "relatedFindings": _jsonable(related_findings),
                    },
                    "sourceRef": {
                        "collection": FINDINGS_COLLECTION,
                        "fingerprint": finding["fingerprint"],
                    },
                })
                if investigation:
                    investigations.append({
                        "investigationId": str(investigation["_id"]),
                        "findingFingerprint": finding["fingerprint"],
                        "status": investigation["status"],
                        "promptVersion": investigation["promptVersion"],
                        "mode": investigation["mode"],
                        "model": investigation.get("model"),
                        "facts": investigation.get("facts", []),
                        "hypotheses": investigation.get("hypotheses", []),
                        "limitations": investigation.get("limitations", []),
                        "narrative": investigation["narrative"],
                        "sourceRef": {
                            "collection": INVESTIGATIONS_COLLECTION,
                            "id": str(investigation["_id"]),
                        },
                    })
                    limitations.update(investigation.get("limitations", []))
                limitations.update(finding.get("limitations", []))
                recommendations.append(_recommendation(finding, investigation))

            checkpoint = self.db[CHECKPOINTS_COLLECTION].find_one(
                {"observer": OBSERVER_NAME}
            ) or {}
            type_counts: dict[str, int] = {}
            for finding in snapshots:
                type_counts[finding["type"]] = type_counts.get(finding["type"], 0) + 1
            incident_snapshots = list(self.db[INCIDENTS_COLLECTION].find(
                {"mergedInto": None, "findingFingerprints": {"$in": [item["fingerprint"] for item in snapshots]}},
                {"_id": 1, "title": 1, "summary": 1, "status": 1, "severity": 1,
                 "priority": 1, "kind": 1, "context": 1, "findingFingerprints": 1,
                 "suggestedRelations": 1},
            ).sort("priority", DESCENDING).limit(limit))
            document = {
                "_id": report_id,
                "runId": run_id,
                "status": "completed",
                "reportVersion": REPORT_VERSION,
                "reportType": report_type,
                "period": {"start": period_start, "end": period_end},
                "createdAt": started_at,
                "completedAt": datetime.now(timezone.utc),
                "sourceToken": checkpoint.get("sourceToken"),
                "provenance": {
                    "observer": OBSERVER_NAME,
                    "observerRunId": checkpoint.get("lastRunId"),
                    "promptVersions": sorted({
                        item["promptVersion"] for item in investigations
                    } or {PROMPT_VERSION}),
                    "models": sorted({
                        item["model"] for item in investigations if item.get("model")
                    }),
                    "toolContracts": list_tools(),
                },
                "summary": {
                    "openFindingsIncluded": len(snapshots),
                    "investigationsIncluded": len(investigations),
                    "recommendations": len(recommendations),
                    "criticalFindings": sum(
                        item["severity"] == "critical" for item in snapshots
                    ),
                    "incidentsIncluded": len(incident_snapshots),
                    "correlatedIncidents": sum(item.get("kind") == "correlated" for item in incident_snapshots),
                    "findingTypes": type_counts,
                    "workforceContext": {
                        "signals": sum(
                            type_counts.get(name, 0)
                            for name in (
                                "possible_operator_support_opportunity",
                                "station_context_issue",
                                "shift_context_issue",
                                "intervention_improvement",
                                "intervention_needs_follow_up",
                            )
                        ),
                        "supportOpportunities": type_counts.get(
                            "possible_operator_support_opportunity", 0
                        ),
                        "contextIssues": (
                            type_counts.get("station_context_issue", 0)
                            + type_counts.get("shift_context_issue", 0)
                        ),
                        "interventionFollowUps": (
                            type_counts.get("intervention_improvement", 0)
                            + type_counts.get("intervention_needs_follow_up", 0)
                        ),
                    },
                },
                "findings": snapshots,
                "incidents": _jsonable(incident_snapshots),
                "investigations": investigations,
                "recommendations": recommendations,
                "limitations": sorted(limitations),
            }
            document["integrityHash"] = _canonical_hash(_integrity_payload(document))
            if existing:
                self.db[REPORTS_COLLECTION].replace_one({"_id": report_id}, document)
            else:
                self.db[REPORTS_COLLECTION].insert_one(document)
            self.db[REPORT_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
                "status": "completed",
                "completedAt": document["completedAt"],
                "integrityHash": document["integrityHash"],
            }})
            return self._result(document)
        except Exception as exc:
            self.db[REPORT_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
                "status": "failed",
                "completedAt": datetime.now(timezone.utc),
                "error": str(exc),
            }})
            raise

    def verify(self, report_id: str) -> dict[str, Any]:
        report = self.db[REPORTS_COLLECTION].find_one({"_id": report_id})
        if not report:
            raise ValueError(f"unknown report: {report_id}")
        expected = _canonical_hash(_integrity_payload(report))
        missing_findings = [
            item["fingerprint"] for item in report["findings"]
            if not self.db[FINDINGS_COLLECTION].find_one({"fingerprint": item["fingerprint"]})
        ]
        missing_investigations = [
            item["investigationId"] for item in report["investigations"]
            if not self.db[INVESTIGATIONS_COLLECTION].find_one({"_id": item["investigationId"]})
        ]
        checks = {
            "integrityHash": expected == report["integrityHash"],
            "findingReferences": not missing_findings,
            "investigationReferences": not missing_investigations,
            "toolContractsStored": bool(report.get("provenance", {}).get("toolContracts")),
            "promptVersionsStored": bool(report.get("provenance", {}).get("promptVersions")),
        }
        return {
            "reportId": report_id,
            "ok": all(checks.values()),
            "checks": checks,
            "missingFindings": missing_findings,
            "missingInvestigations": missing_investigations,
        }

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        return list(self.db[REPORTS_COLLECTION].find(
            {}, {"findings": 0, "investigations": 0, "recommendations": 0}
        ).sort("createdAt", DESCENDING).limit(limit))

    def get(self, report_id: str) -> dict[str, Any]:
        report = self.db[REPORTS_COLLECTION].find_one({"_id": report_id})
        if not report:
            raise ValueError(f"unknown report: {report_id}")
        return report

    @staticmethod
    def _result(document: dict[str, Any], status: str | None = None) -> ReportResult:
        return ReportResult(
            report_id=str(document["_id"]),
            status=status or document["status"],
            report_type=document["reportType"],
            period_start=_jsonable(document["period"]["start"]),
            period_end=_jsonable(document["period"]["end"]),
            findings=len(document["findings"]),
            investigations=len(document["investigations"]),
            recommendations=len(document["recommendations"]),
            integrity_hash=document["integrityHash"],
        )
