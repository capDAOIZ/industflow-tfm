"""Deterministic incident intelligence derived from immutable observer findings."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database

from .action_plans import _identity, proposal_for_finding
from .analytics import TOOLS, run_tool
from .investigator import build_plan
from .observer import FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable
from .db import can_write_analytics, require_analytics_write


INCIDENTS_COLLECTION = "_mip_incidents"
RUNS_COLLECTION = "_mip_incident_runs"
INVESTIGATIONS_COLLECTION = "_mip_incident_investigations"
PLANS_COLLECTION = "_mip_incident_action_plans"
CONTRACT_VERSION = "incident_v1"
INVESTIGATION_VERSION = "incident_investigation_v1"
PLAN_VERSION = "incident_action_plan_v1"
STATUSES = {"new", "investigating", "acting", "monitoring", "resolved"}
ALLOWED_TRANSITIONS = {
    "new": {"investigating", "acting", "monitoring"},
    "investigating": {"acting", "monitoring"},
    "acting": {"monitoring"},
    "monitoring": {"investigating", "acting", "resolved"},
    "resolved": set(),
}
OPERATION_TYPES = {
    "step_failure_concentration", "high_rework_signal", "cycle_time_long_tail",
    "possible_operator_support_opportunity", "station_context_issue",
    "shift_context_issue", "intervention_improvement",
    "intervention_needs_follow_up",
}


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(
        _jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")).hexdigest()


def _value(mapping: Any, *keys: str) -> Any:
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        if mapping.get(key) not in (None, ""):
            return mapping[key]
    return None


def context_for_finding(finding: dict[str, Any]) -> dict[str, Any]:
    subject = finding.get("subject") if isinstance(finding.get("subject"), dict) else {}
    row = finding.get("evidence", {}).get("row", {})
    key = row.get("key") if isinstance(row.get("key"), dict) else {}
    return _jsonable({
        "lineId": _value(subject, "lineId") or _value(row, "lineId"),
        "stationId": (
            _value(subject, "station", "stationId")
            or _value(key, "station", "stationId")
            or _value(row, "station", "stationId")
        ),
        "operation": (
            _value(subject, "step", "stepName")
            or _value(key, "step", "stepName")
            or _value(row, "step", "stepName")
        ),
        "shiftNumber": _value(subject, "shiftNumber") or _value(row, "shiftNumber"),
        "operatorId": _value(subject, "operatorId") or _value(row, "operatorId"),
        "interventionId": _value(subject, "interventionId") or _value(row, "interventionId"),
    })


def strong_key(finding: dict[str, Any]) -> tuple[str, str]:
    context = context_for_finding(finding)
    if (
        finding.get("finding_type") in OPERATION_TYPES
        and context.get("stationId") and context.get("operation")
    ):
        return (
            f"operation:{context['stationId']}:{context['operation']}",
            "same_station_and_operation",
        )
    if (
        finding.get("finding_type") == "low_shift_fulfillment"
        and context.get("lineId") and context.get("shiftNumber") is not None
    ):
        return (
            f"shift:{context['lineId']}:{context['shiftNumber']}",
            "same_line_and_shift",
        )
    return f"finding:{finding['fingerprint']}", "isolated_signal"


def _severity(priority: float) -> str:
    if priority >= .8:
        return "critical"
    if priority >= .55:
        return "high"
    if priority >= .3:
        return "medium"
    return "low"


def _priority(findings: list[dict[str, Any]], confidence: float, has_plan: bool) -> float:
    maximum = max(float(item.get("priority", 0)) for item in findings)
    diversity = min(.08, max(0, len({item["finding_type"] for item in findings}) - 1) * .03)
    persistence = min(.05, max(int(item.get("seenCount", 1)) for item in findings) / 100)
    correlation = .04 * confidence if len(findings) > 1 else 0
    follow_up = .03 if has_plan else 0
    return round(min(1.0, maximum + diversity + persistence + correlation + follow_up), 6)


def _title(findings: list[dict[str, Any]], context: dict[str, Any]) -> str:
    if len(findings) == 1:
        return findings[0]["title"]
    if context.get("operation"):
        return f"Multiple signals affect {context['operation']}"
    if context.get("shiftNumber") is not None:
        return f"Recurring output signal for shift {context['shiftNumber']}"
    return "Multiple operational signals require review"


def _summary(findings: list[dict[str, Any]], reason: str) -> str:
    if len(findings) == 1:
        return findings[0]["summary"]
    return (
        f"{len(findings)} findings share a strong operational context ({reason.replace('_', ' ')}). "
        "This correlation does not demonstrate a common cause."
    )


def _weak_suggestions(groups: list[dict[str, Any]]) -> None:
    for incident in groups:
        suggestions: list[dict[str, Any]] = []
        left = incident["context"]
        for other in groups:
            if other["_id"] == incident["_id"]:
                continue
            right = other["context"]
            reason = None
            if left.get("stationId") and left.get("stationId") == right.get("stationId"):
                reason = "same_station_different_or_unknown_operation"
            elif (
                left.get("lineId") and left.get("lineId") == right.get("lineId")
                and left.get("shiftNumber") == right.get("shiftNumber")
            ):
                reason = "shared_line_and_shift_context"
            if reason:
                related_context = (
                    other["context"].get("operation")
                    or (
                        f"shift {other['context'].get('shiftNumber')}"
                        if other["context"].get("shiftNumber") is not None else None
                    )
                    or other["context"].get("stationId")
                    or other["_id"]
                )
                suggestions.append({
                    "incidentId": other["_id"],
                    "reason": f"{other['title']} — {related_context} — {reason}",
                    "correlationBasis": reason,
                    "confirmed": False, "confidence": .45,
                    "title": other["title"],
                    "severity": other["severity"],
                    "priority": other["priority"],
                    "kind": other["kind"],
                    "context": other["context"],
                    "findingTypes": other["findingTypes"],
                })
        incident["suggestedRelations"] = sorted(
            suggestions,
            key=lambda item: (-item["priority"], item["title"], item["incidentId"]),
        )[:4]


class IncidentService:
    def __init__(self, db: Database):
        self.db = db
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        if not can_write_analytics(self.db):
            return
        self.db[INCIDENTS_COLLECTION].create_index([("correlationKey", ASCENDING)], unique=True)
        self.db[INCIDENTS_COLLECTION].create_index([("status", ASCENDING), ("priority", DESCENDING)])
        self.db[INCIDENTS_COLLECTION].create_index([("findingFingerprints", ASCENDING)])
        self.db[RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])
        self.db[INVESTIGATIONS_COLLECTION].create_index([("incidentId", ASCENDING), ("createdAt", DESCENDING)])
        self.db[PLANS_COLLECTION].create_index([("incidentId", ASCENDING)], unique=True)

    def rebuild(self) -> dict[str, Any]:
        require_analytics_write(self.db, "incident rebuild")
        run_id = str(uuid4())
        now = datetime.now(timezone.utc)
        original_hashes = {
            finding["fingerprint"]: _hash(finding)
            for finding in self.db[FINDINGS_COLLECTION].find({"observer": OBSERVER_NAME, "status": "open"})
        }
        findings = list(self.db[FINDINGS_COLLECTION].find(
            {"observer": OBSERVER_NAME, "status": "open"}
        ).sort([("fingerprint", ASCENDING)]))
        buckets: dict[str, dict[str, Any]] = {}
        for finding in findings:
            key, reason = strong_key(finding)
            buckets.setdefault(key, {"reason": reason, "findings": []})["findings"].append(finding)

        groups: list[dict[str, Any]] = []
        for key in sorted(buckets):
            items = sorted(buckets[key]["findings"], key=lambda item: item["fingerprint"])
            primary = max(items, key=lambda item: (item.get("priority", 0), item["fingerprint"]))
            context = context_for_finding(primary)
            existing = self.db[INCIDENTS_COLLECTION].find_one({"correlationKey": key}) or {}
            plan = self.db[PLANS_COLLECTION].find_one({"incidentId": existing.get("_id")})
            confidence = .95 if len(items) > 1 else 1.0
            priority = _priority(items, confidence, bool(plan))
            groups.append({
                "_id": existing.get("_id") or f"inc_{_hash(key)[:20]}",
                "contractVersion": CONTRACT_VERSION,
                "correlationVersion": "incident_correlation_v1",
                "correlationKey": key,
                "correlationReason": buckets[key]["reason"],
                "correlationConfidence": confidence,
                "kind": "correlated" if len(items) > 1 else "single_signal",
                "title": _title(items, context),
                "summary": _summary(items, buckets[key]["reason"]),
                "status": existing.get("status", "new"),
                "priority": priority,
                "severity": _severity(priority),
                "context": context,
                "findingFingerprints": [item["fingerprint"] for item in items],
                "primaryFindingFingerprint": primary["fingerprint"],
                "findingTypes": sorted({item["finding_type"] for item in items}),
                "suggestedRelations": [],
                "lastInvestigationId": existing.get("lastInvestigationId"),
                "primaryActionPlanId": plan.get("_id") if plan else None,
                "firstDetectedAt": existing.get("firstDetectedAt") or min(
                    item.get("firstSeenAt", now) for item in items
                ),
                "lastDetectedAt": max(item.get("lastSeenAt", now) for item in items),
                "updatedAt": now,
                "history": existing.get("history", []),
                "mergedInto": None,
            })
        _weak_suggestions(groups)
        active_ids = {item["_id"] for item in groups}
        for incident in groups:
            existing = self.db[INCIDENTS_COLLECTION].find_one({"_id": incident["_id"]})
            previous = set(existing.get("findingFingerprints", [])) if existing else set()
            current = set(incident["findingFingerprints"])
            history = list(incident["history"])
            if not existing:
                history.append({"at": now, "event": "created", "detail": incident["correlationReason"]})
            elif previous != current:
                history.append({
                    "at": now, "event": "membership_changed",
                    "added": sorted(current - previous), "removed": sorted(previous - current),
                })
            if existing and existing.get("status") == "resolved" and current:
                incident["status"] = "monitoring"
                history.append({"at": now, "event": "reopened", "from": "resolved", "to": "monitoring"})
            incident["history"] = history
            self.db[INCIDENTS_COLLECTION].replace_one({"_id": incident["_id"]}, incident, upsert=True)

        for old in self.db[INCIDENTS_COLLECTION].find({"_id": {"$nin": list(active_ids)}, "mergedInto": None}):
            destinations = [
                group for group in groups
                if set(old.get("findingFingerprints", [])) & set(group["findingFingerprints"])
            ]
            if destinations:
                destination = max(destinations, key=lambda item: len(item["findingFingerprints"]))
                self.db[INCIDENTS_COLLECTION].update_one({"_id": old["_id"]}, {"$set": {
                    "mergedInto": destination["_id"], "status": "resolved", "updatedAt": now,
                }, "$push": {"history": {
                    "at": now, "event": "merged", "mergedInto": destination["_id"],
                }}})

        preserved = all(
            _hash(self.db[FINDINGS_COLLECTION].find_one({"fingerprint": fingerprint})) == digest
            for fingerprint, digest in original_hashes.items()
        )
        document = {
            "_id": run_id, "contractVersion": CONTRACT_VERSION, "status": "completed",
            "startedAt": now, "completedAt": datetime.now(timezone.utc),
            "findings": len(findings), "incidents": len(groups),
            "correlated": sum(item["kind"] == "correlated" for item in groups),
            "singleSignal": sum(item["kind"] == "single_signal" for item in groups),
            "findingsPreserved": preserved,
        }
        self.db[RUNS_COLLECTION].insert_one(document)
        return document

    def list(
        self, limit: int = 20, status: str | None = None, severity: str | None = None,
        line_id: str | None = None, station_id: str | None = None,
        shift_number: int | None = None,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if status and status not in STATUSES:
            raise ValueError(f"invalid incident status: {status}")
        query: dict[str, Any] = {"mergedInto": None}
        if status:
            query["status"] = status
        if severity:
            if severity not in {"low", "medium", "high", "critical"}:
                raise ValueError(f"invalid incident severity: {severity}")
            query["severity"] = severity
        if line_id:
            query["context.lineId"] = line_id
        if station_id:
            query["context.stationId"] = station_id
        if shift_number is not None:
            query["context.shiftNumber"] = shift_number
        return list(self.db[INCIDENTS_COLLECTION].find(query).sort(
            [("priority", DESCENDING), ("lastDetectedAt", DESCENDING)]
        ).limit(limit))

    def get(self, incident_id: str) -> dict[str, Any]:
        incident = self.db[INCIDENTS_COLLECTION].find_one({"_id": incident_id})
        if not incident:
            raise ValueError(f"unknown incident: {incident_id}")
        return incident

    def detail(self, incident_id: str) -> dict[str, Any]:
        incident = self.get(incident_id)
        return {
            "contractVersion": "incident_detail_v1",
            "incident": incident,
            "findings": list(self.db[FINDINGS_COLLECTION].find(
                {"fingerprint": {"$in": incident["findingFingerprints"]}}, {"_id": 0}
            ).sort("priority", DESCENDING)),
            "investigations": list(self.db[INVESTIGATIONS_COLLECTION].find(
                {"incidentId": incident_id}
            ).sort("createdAt", DESCENDING)),
            "actionPlanProposal": self.plan_proposal(incident_id),
            "actionPlan": self.db[PLANS_COLLECTION].find_one({"incidentId": incident_id}),
        }

    def update_status(self, incident_id: str, status: str, confirmed: bool = False) -> dict[str, Any]:
        require_analytics_write(self.db, "incident status update")
        incident = self.get(incident_id)
        current = incident["status"]
        if status not in STATUSES or status not in ALLOWED_TRANSITIONS[current]:
            raise ValueError(f"invalid incident status transition: {current} -> {status}")
        if status == "resolved":
            if not confirmed:
                raise ValueError("explicit confirmation is required to resolve an incident")
            plan = self.db[PLANS_COLLECTION].find_one({"incidentId": incident_id})
            if not plan or not plan.get("validations"):
                raise ValueError("resolution requires validated evidence")
        now = datetime.now(timezone.utc)
        self.db[INCIDENTS_COLLECTION].update_one({"_id": incident_id}, {
            "$set": {"status": status, "updatedAt": now},
            "$push": {"history": {"at": now, "event": "status_changed", "from": current, "to": status}},
        })
        return self.get(incident_id)

    def investigate(self, incident_id: str) -> dict[str, Any]:
        require_analytics_write(self.db, "incident investigation")
        incident = self.get(incident_id)
        findings = list(self.db[FINDINGS_COLLECTION].find(
            {"fingerprint": {"$in": incident["findingFingerprints"]}}
        ).sort("priority", DESCENDING))
        calls: list[dict[str, Any]] = []
        seen: set[str] = set()
        for finding in findings:
            for call in build_plan(finding).tool_calls:
                identity = _hash({"tool": call.tool, "parameters": call.parameters})
                if call.tool in TOOLS and identity not in seen and len(calls) < 3:
                    seen.add(identity)
                    calls.append({"tool": call.tool, "parameters": call.parameters, "purpose": call.purpose})
        results = [
            {"purpose": call["purpose"], **_jsonable(run_tool(self.db, call["tool"], call["parameters"]).to_dict())}
            for call in calls
        ]
        now = datetime.now(timezone.utc)
        investigation = {
            "_id": str(uuid4()), "contractVersion": INVESTIGATION_VERSION,
            "incidentId": incident_id, "status": "completed" if results else "insufficient_evidence",
            "createdAt": now, "completedAt": now, "primaryFindingFingerprint": incident["primaryFindingFingerprint"],
            "toolRuns": results,
            "facts": [{"tool": item["tool"], "rows": len(item["rows"])} for item in results],
            "hypotheses": [{
                "statement": "Linked signals may share operational context, but grouping does not demonstrate a common cause.",
                "classification": "hypothesis_not_causality",
            }],
            "limitations": [
                "Only approved read-only tools were executed.",
                "Incident correlation does not prove causality.",
                "Operational validation is required.",
            ],
        }
        self.db[INVESTIGATIONS_COLLECTION].insert_one(investigation)
        self.db[INCIDENTS_COLLECTION].update_one({"_id": incident_id}, {
            "$set": {"lastInvestigationId": investigation["_id"], "status": "investigating", "updatedAt": now},
            "$push": {"history": {"at": now, "event": "investigated", "investigationId": investigation["_id"]}},
        })
        return investigation

    def plan_proposal(self, incident_id: str) -> dict[str, Any] | None:
        incident = self.get(incident_id)
        findings = list(self.db[FINDINGS_COLLECTION].find(
            {"fingerprint": {"$in": incident["findingFingerprints"]}}
        ).sort("priority", DESCENDING))
        proposals: list[dict[str, Any]] = []
        types: set[str] = set()
        for finding in findings:
            if finding["finding_type"] in types:
                continue
            try:
                proposals.append(proposal_for_finding(finding))
                types.add(finding["finding_type"])
            except ValueError:
                continue
            if len(proposals) == 3:
                break
        if not proposals:
            return None
        return {
            "contractVersion": PLAN_VERSION, "incidentId": incident_id,
            "objective": f"Validate and monitor {incident['title'].lower()}.",
            "ownerRole": proposals[0]["ownerRole"],
            "steps": proposals[0]["steps"],
            "baselines": [proposal["baseline"] for proposal in proposals],
            "targets": [proposal["target"] for proposal in proposals],
            "limitations": sorted({item for proposal in proposals for item in proposal["limitations"]}),
        }

    def create_plan(self, incident_id: str, confirmed: bool, target_days: int = 14) -> dict[str, Any]:
        require_analytics_write(self.db, "incident action plan creation")
        if not confirmed:
            raise ValueError("explicit confirmation is required to create an incident action plan")
        existing = self.db[PLANS_COLLECTION].find_one({"incidentId": incident_id})
        if existing:
            return existing
        proposal = self.plan_proposal(incident_id)
        if not proposal:
            raise ValueError("incident has no supported action plan proposal")
        now = datetime.now(timezone.utc)
        plan = {
            "_id": str(uuid4()), **proposal, "status": "open", "outcome": None,
            "createdAt": now, "updatedAt": now, "targetDate": now + timedelta(days=target_days),
            "validations": [], "history": [{"at": now, "event": "created"}],
        }
        self.db[PLANS_COLLECTION].insert_one(plan)
        self.db[INCIDENTS_COLLECTION].update_one({"_id": incident_id}, {"$set": {
            "primaryActionPlanId": plan["_id"], "status": "acting", "updatedAt": now,
        }})
        return plan

    def validate(self, incident_id: str) -> dict[str, Any]:
        require_analytics_write(self.db, "incident validation")
        plan = self.db[PLANS_COLLECTION].find_one({"incidentId": incident_id})
        if not plan:
            raise ValueError("incident has no confirmed action plan")
        metrics = []
        for baseline, target in zip(plan["baselines"], plan["targets"]):
            result = run_tool(self.db, baseline["tool"], baseline["parameters"])
            current = next(
                (row for row in result.rows if _identity(_jsonable(row)) == baseline["rowIdentity"]), None
            )
            current_value = current.get(baseline["metric"]) if current else None
            sufficient = isinstance(current_value, (int, float))
            relative = (
                (current_value - baseline["value"]) / abs(baseline["value"])
                if sufficient and baseline["value"] not in (0, 0.0) else None
            )
            threshold = target["relativeImprovement"]
            if not sufficient:
                outcome = "insufficient_evidence"
            elif target["direction"] == "higher":
                outcome = "improved" if relative >= threshold else "worsened" if relative <= -threshold else "unchanged"
            else:
                outcome = "improved" if relative <= -threshold else "worsened" if relative >= threshold else "unchanged"
            metrics.append({
                "tool": result.tool, "readOnly": result.evidence.get("readOnly") is True,
                "metric": baseline["metric"], "baselineValue": baseline["value"],
                "currentValue": current_value, "relativeDifference": relative,
                "sufficientEvidence": sufficient, "outcome": outcome,
            })
        outcomes = {metric["outcome"] for metric in metrics}
        aggregate = (
            "insufficient_evidence" if outcomes == {"insufficient_evidence"}
            else "worsened" if "worsened" in outcomes
            else "improved" if "improved" in outcomes and outcomes <= {"improved", "unchanged"}
            else "unchanged"
        )
        validation = {"_id": str(uuid4()), "at": datetime.now(timezone.utc), "outcome": aggregate, "metrics": metrics}
        self.db[PLANS_COLLECTION].update_one({"_id": plan["_id"]}, {
            "$set": {"status": "validation_pending", "outcome": aggregate, "updatedAt": validation["at"]},
            "$push": {"validations": validation, "history": {"at": validation["at"], "event": "validated", "outcome": aggregate}},
        })
        self.db[INCIDENTS_COLLECTION].update_one({"_id": incident_id}, {"$set": {
            "status": "monitoring", "resolutionProposed": aggregate == "improved", "updatedAt": validation["at"],
        }})
        return validation
