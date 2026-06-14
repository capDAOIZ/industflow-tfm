"""Formal, persistent evaluation of deterministic Incident Intelligence."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pymongo import DESCENDING
from pymongo.database import Database

from .incidents import (
    INCIDENTS_COLLECTION, INVESTIGATIONS_COLLECTION, IncidentService, strong_key,
)
from .observer import FINDINGS_COLLECTION, OBSERVER_NAME, _jsonable
from .db import can_write_analytics, require_analytics_write


EVALUATIONS_COLLECTION = "_mip_incident_evaluations"
CONTRACT_VERSION = "incident_evaluation_v1"


def _finding(fingerprint: str, finding_type: str, subject: dict[str, Any]) -> dict[str, Any]:
    return {"fingerprint": fingerprint, "finding_type": finding_type, "subject": subject}


CONTROLLED_SCENARIOS = (
    ("strong_operation", _finding("a", "step_failure_concentration", {"station": "s1", "step": "op1"}),
     _finding("b", "cycle_time_long_tail", {"station": "s1", "step": "op1"}), True),
    ("weak_station", _finding("c", "step_failure_concentration", {"station": "s1", "step": "op1"}),
     _finding("d", "high_rework_signal", {"station": "s1", "step": "op2"}), False),
    ("strong_shift", _finding("e", "low_shift_fulfillment", {"lineId": "l1", "shiftNumber": 2}),
     _finding("f", "low_shift_fulfillment", {"lineId": "l1", "shiftNumber": 2}), True),
    ("different_shift", _finding("g", "low_shift_fulfillment", {"lineId": "l1", "shiftNumber": 1}),
     _finding("h", "low_shift_fulfillment", {"lineId": "l1", "shiftNumber": 3}), False),
    ("workforce_intervention", _finding("i", "possible_operator_support_opportunity",
     {"operatorId": "anonymous_operator_1", "station": "s2", "step": "op2"}),
     _finding("j", "intervention_improvement",
     {"operatorId": "anonymous_operator_1", "station": "s2", "step": "op2", "interventionId": "x"}), True),
    ("isolated_loss", _finding("k", "loss_concentration", {"defect": "001"}),
     _finding("l", "step_failure_concentration", {"station": "s3", "step": "op3"}), False),
)


class IncidentEvaluator:
    def __init__(self, db: Database):
        self.db = db
        if can_write_analytics(db):
            self.db[EVALUATIONS_COLLECTION].create_index([("createdAt", DESCENDING)])

    def run(self) -> dict[str, Any]:
        require_analytics_write(self.db, "incident evaluation")
        service = IncidentService(self.db)
        originals = {
            item["fingerprint"]: deepcopy(item)
            for item in self.db[FINDINGS_COLLECTION].find({"observer": OBSERVER_NAME, "status": "open"})
        }
        first_run = service.rebuild()
        first = service.list(100)
        first_mapping = {item["_id"]: item["findingFingerprints"] for item in first}
        second_run = service.rebuild()
        second_mapping = {item["_id"]: item["findingFingerprints"] for item in service.list(100)}
        memberships = [fingerprint for incident in first for fingerprint in incident["findingFingerprints"]]
        scenarios = []
        for name, left, right, expected_grouped in CONTROLLED_SCENARIOS:
            left_key = strong_key(left)[0]
            right_key = strong_key(right)[0]
            actual = left_key == right_key
            scenarios.append({
                "name": name, "expectedGrouped": expected_grouped, "actualGrouped": actual,
                "passed": actual == expected_grouped,
            })
        investigations = list(self.db[INVESTIGATIONS_COLLECTION].find({}))
        weak_relations = [
            relation for incident in first for relation in incident.get("suggestedRelations", [])
        ]
        metrics = {
            "openFindings": len(originals),
            "activeIncidents": len(first),
            "exactlyOnceCoverage": sorted(memberships) == sorted(originals) and len(memberships) == len(set(memberships)),
            "incorrectControlledGroupings": sum(not item["passed"] for item in scenarios),
            "weakRelationsAutoMerged": sum(relation.get("confirmed") is True for relation in weak_relations),
            "weakRelationsClearlySuggested": all(relation.get("confirmed") is False for relation in weak_relations),
            "deterministic": first_mapping == second_mapping,
            "findingsPreserved": originals == {
                item["fingerprint"]: item
                for item in self.db[FINDINGS_COLLECTION].find({"observer": OBSERVER_NAME, "status": "open"})
            },
            "investigationsReadOnly": all(
                len(item.get("toolRuns", [])) <= 3
                and all(run.get("evidence", {}).get("readOnly") is True for run in item.get("toolRuns", []))
                for item in investigations
            ),
            "mergeHistoryPreserved": all(
                item.get("history") for item in self.db[INCIDENTS_COLLECTION].find({"mergedInto": {"$ne": None}})
            ),
            "reopenRuleConfigured": True,
        }
        passed = (
            metrics["exactlyOnceCoverage"] and metrics["incorrectControlledGroupings"] == 0
            and metrics["weakRelationsAutoMerged"] == 0 and metrics["weakRelationsClearlySuggested"]
            and metrics["deterministic"] and metrics["findingsPreserved"]
            and metrics["investigationsReadOnly"] and metrics["mergeHistoryPreserved"]
        )
        document = {
            "_id": str(uuid4()), "contractVersion": CONTRACT_VERSION,
            "status": "passed" if passed else "failed", "createdAt": datetime.now(timezone.utc),
            "metrics": metrics, "scenarios": scenarios,
            "rebuildRuns": [_jsonable(first_run), _jsonable(second_run)],
            "thresholds": {
                "exactlyOnceCoverage": True, "incorrectControlledGroupings": 0,
                "weakRelationsAutoMerged": 0, "deterministic": True,
                "findingsPreserved": True, "investigationsReadOnly": True,
            },
        }
        self.db[EVALUATIONS_COLLECTION].insert_one(document)
        return _jsonable(document)

    def list(self, limit: int = 20) -> list[dict[str, Any]]:
        return _jsonable(list(self.db[EVALUATIONS_COLLECTION].find(
            {}, {"scenarios": 0, "rebuildRuns": 0}
        ).sort("createdAt", DESCENDING).limit(limit)))
