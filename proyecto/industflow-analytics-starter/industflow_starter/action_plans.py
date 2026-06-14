"""Confirmed, auditable action plans derived from persisted findings."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from bson import ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .analytics import TOOLS, run_tool
from .observer import FINDINGS_COLLECTION
from .db import can_write_analytics, require_analytics_write


ACTION_PLANS_COLLECTION = "_mip_action_plans"
CONTRACT_VERSION = "action_plan_v1"
STATUSES = {"open", "in_progress", "validation_pending", "completed", "dismissed"}
OUTCOMES = {"improved", "unchanged", "worsened", "insufficient_evidence"}
ALLOWED_TRANSITIONS = {
    "open": {"in_progress", "dismissed"},
    "in_progress": {"validation_pending", "dismissed"},
    "validation_pending": {"in_progress", "completed", "dismissed"},
    "completed": set(),
    "dismissed": set(),
}

TEMPLATES = {
    "loss_concentration": {
        "ownerRole": "quality",
        "objective": "Validate and reduce the leading concentration of completed NOK products.",
        "steps": [
            "Confirm the leading loss category against the linked evidence.",
            "Review the affected product and creation context with Quality and Production.",
            "Record the operational condition observed during validation.",
            "Repeat the same read-only measurement after the agreed corrective action.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "low_shift_fulfillment": {
        "ownerRole": "production_owner",
        "objective": "Validate the output gap and improve creating fulfillment in the same line and shift context.",
        "steps": [
            "Review the affected line and shift log.",
            "Validate expected output and observed creating output.",
            "Check recorded downtime and process constraints.",
            "Repeat the same shift-performance measurement after operational review.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "higher"},
    },
    "step_failure_concentration": {
        "ownerRole": "quality",
        "objective": "Validate recurring failure conditions for the affected step and station.",
        "steps": [
            "Inspect the linked step and station evidence.",
            "Validate recurring failure conditions with Quality and Process Engineering.",
            "Document the condition selected for correction.",
            "Repeat the same failure measurement after the review.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "high_rework_signal": {
        "ownerRole": "process_engineering",
        "objective": "Validate repeated attempts and reduce the comparable rework signal.",
        "steps": [
            "Confirm that repeated attempts represent a relevant rework signal.",
            "Review the affected step and station context.",
            "Document the process adjustment selected for validation.",
            "Repeat the same rework-rate measurement.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "cycle_time_long_tail": {
        "ownerRole": "process_engineering",
        "objective": "Validate extreme cycle instances and reduce long-tail instability.",
        "steps": [
            "Review the longest comparable cycle instances.",
            "Validate station, process and assignment context.",
            "Document the condition selected for operational review.",
            "Repeat the same cycle-time-tail measurement.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "possible_operator_support_opportunity": {
        "ownerRole": "training_support",
        "objective": "Validate whether this pseudonymous comparable context may benefit from operational support.",
        "steps": [
            "Confirm sufficient comparable samples.",
            "Review product mix, assignment, station conditions and process context.",
            "Validate any support action without evaluating individual capability.",
            "Repeat the same comparable-context measurement.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "station_context_issue": {
        "ownerRole": "maintenance",
        "objective": "Validate and reduce the station-wide context signal.",
        "steps": [
            "Confirm the signal continues across multiple pseudonymous operators.",
            "Inspect station-wide process and equipment conditions.",
            "Document the station action selected for validation.",
            "Repeat the same station-context comparison.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "shift_context_issue": {
        "ownerRole": "production_owner",
        "objective": "Validate and reduce the shift-wide context signal.",
        "steps": [
            "Confirm the signal continues across stations and pseudonymous operators.",
            "Review shift-wide production and process conditions.",
            "Document the shift action selected for validation.",
            "Repeat the same context comparison.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
    "intervention_improvement": {
        "ownerRole": "training_support",
        "objective": "Confirm whether the observed improvement persists in another comparable period.",
        "steps": [
            "Confirm before-and-after samples remain comparable.",
            "Review possible unrecorded contextual changes.",
            "Collect another comparable follow-up period.",
        ],
        "target": {"relativeImprovement": 0.0, "direction": "maintain"},
    },
    "intervention_needs_follow_up": {
        "ownerRole": "training_support",
        "objective": "Collect sufficient comparable evidence and review the support intervention.",
        "steps": [
            "Confirm before-and-after sample sufficiency.",
            "Review the intervention and comparable context.",
            "Collect another comparable follow-up period.",
        ],
        "target": {"relativeImprovement": 0.10, "direction": "lower"},
    },
}

METRICS = {
    "loss_concentration": ("shareOfLoss", "lower"),
    "low_shift_fulfillment": ("creatingFulfillment", "higher"),
    "step_failure_concentration": ("failedSteps", "lower"),
    "high_rework_signal": ("reworkRate", "lower"),
    "cycle_time_long_tail": ("tailRatio", "lower"),
    "possible_operator_support_opportunity": ("retryRate", "lower"),
    "station_context_issue": ("retryRate", "lower"),
    "shift_context_issue": ("retryRate", "lower"),
    "intervention_improvement": ("retryRateDelta", "lower"),
    "intervention_needs_follow_up": ("retryRateDelta", "lower"),
}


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


def _hash(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        _jsonable(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _identity(row: dict[str, Any]) -> str:
    excluded = {
        "lossCount", "shareOfLoss", "created", "finished", "expectedCreatingOutput",
        "expectedPackingOutput", "creatingFulfillment", "packingFulfillment",
        "downtimeMinutes", "failedSteps", "steps", "retriedSteps", "reworkRate",
        "samples", "avgSec", "p50Sec", "p95Sec", "tailRatio", "retryRate",
        "failureRate", "cycleRatio", "retryDelta", "operatorRetryRate",
        "contextRetryRate", "operatorCount", "affectedOperatorCount",
        "contextSamples", "stationRetryRate", "before", "after",
        "retryRateDelta", "sufficientEvidence", "outcome",
    }
    return _hash({key: value for key, value in row.items() if key not in excluded})


def proposal_for_finding(finding: dict[str, Any]) -> dict[str, Any]:
    finding_type = finding.get("finding_type")
    if finding_type not in TEMPLATES or finding_type not in METRICS:
        raise ValueError(f"unsupported finding type for action plan: {finding_type}")
    evidence = finding.get("evidence", {})
    tool = evidence.get("tool")
    if tool not in TOOLS:
        raise ValueError("finding does not reference an approved read-only tool")
    row = _jsonable(evidence.get("row", {}))
    metric, direction = METRICS[finding_type]
    if metric not in row or not isinstance(row.get(metric), (int, float)):
        raise ValueError(f"finding evidence does not contain metric: {metric}")
    template = TEMPLATES[finding_type]
    return {
        "contractVersion": CONTRACT_VERSION,
        "findingFingerprint": finding["fingerprint"],
        "findingType": finding_type,
        "problem": finding["summary"],
        "rationale": finding["summary"],
        "ownerRole": template["ownerRole"],
        "objective": template["objective"],
        "steps": [{"order": index + 1, "text": text} for index, text in enumerate(template["steps"])],
        "baseline": {
            "tool": tool,
            "parameters": _jsonable(evidence.get("parameters", {})),
            "row": row,
            "rowIdentity": _identity(row),
            "metric": metric,
            "value": row[metric],
            "sampleSize": row.get("samples", row.get("steps", row.get("lossCount"))),
        },
        "target": {**template["target"], "metric": metric, "direction": direction},
        "limitations": sorted(set(
            finding.get("limitations", [])
            + ["Operational validation is required; this plan does not prove causality."]
        )),
        "classification": "decision_support_not_automatic_action",
    }


class ActionPlanService:
    def __init__(self, db: Database):
        self.db = db
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        collection = self.db[ACTION_PLANS_COLLECTION]
        collection.create_index([("findingFingerprint", ASCENDING)], unique=True)
        collection.create_index([("status", ASCENDING), ("createdAt", DESCENDING)])
        collection.create_index([("ownerRole", ASCENDING), ("targetDate", ASCENDING)])

    def proposal(self, fingerprint: str) -> dict[str, Any]:
        finding = self.db[FINDINGS_COLLECTION].find_one({"fingerprint": fingerprint})
        if not finding:
            raise ValueError(f"unknown finding fingerprint: {fingerprint}")
        return proposal_for_finding(finding)

    def create(
        self,
        fingerprint: str,
        confirmed: bool,
        investigation_id: str | None = None,
        report_id: str | None = None,
        target_days: int = 14,
    ) -> dict[str, Any]:
        require_analytics_write(self.db, "action plan creation")
        if not confirmed:
            raise ValueError("explicit confirmation is required to create an action plan")
        existing = self.db[ACTION_PLANS_COLLECTION].find_one(
            {"findingFingerprint": fingerprint}
        )
        if existing:
            return existing
        proposal = self.proposal(fingerprint)
        now = datetime.now(timezone.utc)
        document = {
            "_id": str(uuid4()),
            **proposal,
            "investigationId": investigation_id,
            "reportId": report_id,
            "status": "open",
            "outcome": None,
            "createdAt": now,
            "updatedAt": now,
            "targetDate": now + timedelta(days=max(1, min(target_days, 90))),
            "validations": [],
            "history": [{
                "at": now, "event": "created", "from": None, "to": "open",
                "detail": "Created after explicit user confirmation.",
            }],
            "integrityHash": None,
        }
        self.db[ACTION_PLANS_COLLECTION].insert_one(document)
        return document

    def list(self, limit: int = 20, status: str | None = None) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if status and status not in STATUSES:
            raise ValueError(f"invalid action plan status: {status}")
        query = {"status": status} if status else {}
        return list(self.db[ACTION_PLANS_COLLECTION].find(query).sort("updatedAt", DESCENDING).limit(limit))

    def get(self, plan_id: str) -> dict[str, Any]:
        plan = self.db[ACTION_PLANS_COLLECTION].find_one({"_id": plan_id})
        if not plan:
            raise ValueError(f"unknown action plan: {plan_id}")
        return plan

    def update_status(self, plan_id: str, status: str) -> dict[str, Any]:
        require_analytics_write(self.db, "action plan status update")
        if status not in STATUSES:
            raise ValueError(f"invalid action plan status: {status}")
        plan = self.get(plan_id)
        current = plan["status"]
        if status not in ALLOWED_TRANSITIONS[current]:
            raise ValueError(f"invalid status transition: {current} -> {status}")
        if status == "completed" and not plan.get("validations"):
            raise ValueError("a plan requires at least one validation before completion")
        now = datetime.now(timezone.utc)
        update: dict[str, Any] = {
            "status": status,
            "updatedAt": now,
            "integrityHash": None,
        }
        if status in {"completed", "dismissed"}:
            update["completedAt"] = now
        self.db[ACTION_PLANS_COLLECTION].update_one(
            {"_id": plan_id},
            {
                "$set": update,
                "$push": {"history": {
                    "at": now, "event": "status_changed", "from": current, "to": status,
                }},
            },
        )
        plan = self.get(plan_id)
        if status == "completed":
            integrity = _hash({key: value for key, value in plan.items() if key != "integrityHash"})
            self.db[ACTION_PLANS_COLLECTION].update_one(
                {"_id": plan_id}, {"$set": {"integrityHash": integrity}}
            )
            plan["integrityHash"] = integrity
        return plan

    def validate(self, plan_id: str) -> dict[str, Any]:
        require_analytics_write(self.db, "action plan validation")
        plan = self.get(plan_id)
        baseline = plan["baseline"]
        result = run_tool(self.db, baseline["tool"], baseline["parameters"])
        current = next(
            (row for row in result.rows if _identity(_jsonable(row)) == baseline["rowIdentity"]),
            None,
        )
        current_value = current.get(baseline["metric"]) if current else None
        baseline_value = baseline["value"]
        sufficient = current is not None and isinstance(current_value, (int, float))
        absolute = current_value - baseline_value if sufficient else None
        relative = (
            absolute / abs(baseline_value)
            if sufficient and baseline_value not in (0, 0.0)
            else None
        )
        direction = plan["target"]["direction"]
        threshold = plan["target"]["relativeImprovement"]
        if not sufficient:
            outcome = "insufficient_evidence"
        elif direction == "higher":
            outcome = "improved" if relative is not None and relative >= threshold else (
                "worsened" if relative is not None and relative <= -threshold else "unchanged"
            )
        elif direction == "maintain":
            outcome = "unchanged" if relative is None or abs(relative) < .10 else (
                "improved" if relative < 0 else "worsened"
            )
        else:
            outcome = "improved" if relative is not None and relative <= -threshold else (
                "worsened" if relative is not None and relative >= threshold else "unchanged"
            )
        now = datetime.now(timezone.utc)
        validation = {
            "_id": str(uuid4()),
            "at": now,
            "tool": result.tool,
            "parameters": _jsonable(result.parameters),
            "readOnly": result.evidence.get("readOnly") is True,
            "baselineValue": baseline_value,
            "currentValue": current_value,
            "absoluteDifference": absolute,
            "relativeDifference": relative,
            "sampleSize": current.get("samples", current.get("steps", current.get("lossCount"))) if current else None,
            "sufficientEvidence": sufficient,
            "outcome": outcome,
            "warnings": result.warnings,
            "currentRow": _jsonable(current),
        }
        self.db[ACTION_PLANS_COLLECTION].update_one(
            {"_id": plan_id},
            {
                "$set": {
                    "status": "validation_pending",
                    "outcome": outcome,
                    "updatedAt": now,
                    "integrityHash": None,
                },
                "$push": {
                    "validations": validation,
                    "history": {
                        "at": now, "event": "validated", "from": plan["status"],
                        "to": "validation_pending", "detail": outcome,
                    },
                },
            },
        )
        return validation

    def verify(self, plan_id: str) -> dict[str, Any]:
        plan = self.get(plan_id)
        expected = plan.get("integrityHash")
        actual = _hash({key: value for key, value in plan.items() if key != "integrityHash"})
        return {
            "planId": plan_id,
            "completed": plan.get("status") == "completed",
            "storedHash": expected,
            "calculatedHash": actual,
            "ok": bool(expected) and expected == actual,
        }
