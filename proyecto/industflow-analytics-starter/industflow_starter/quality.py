"""Data-quality profile based on the executable domain contract."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

from pymongo.database import Database


Severity = Literal["info", "warning", "error"]


@dataclass(frozen=True)
class QualityFinding:
    name: str
    severity: Severity
    value: int | float | str
    detail: str


@dataclass(frozen=True)
class QualityReport:
    ok: bool
    findings: list[QualityFinding]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "findings": [asdict(finding) for finding in self.findings],
        }


def _single_group(db: Database, collection: str, pipeline: list[dict]) -> dict:
    rows = list(db[collection].aggregate(pipeline))
    return rows[0] if rows else {}


def build_quality_report(db: Database) -> QualityReport:
    """Profile structural validity and known analytical limitations."""
    findings: list[QualityFinding] = []

    product = _single_group(db, "products", [
        {"$match": {"deleted": False}},
        {"$group": {
            "_id": None,
            "total": {"$sum": 1},
            "completed": {"$sum": {"$cond": ["$done", 1, 0]}},
            "completedNok": {"$sum": {"$cond": [
                {"$and": ["$done", {"$eq": ["$status", False]}]}, 1, 0
            ]}},
            "nokWithoutDefect": {"$sum": {"$cond": [
                {"$and": [
                    "$done",
                    {"$eq": ["$status", False]},
                    {"$eq": [{"$type": "$productDefect.defectCode"}, "missing"]},
                ]}, 1, 0
            ]}},
            "okWithDefect": {"$sum": {"$cond": [
                {"$and": [
                    {"$eq": ["$status", True]},
                    {"$ne": [{"$type": "$productDefect.defectCode"}, "missing"]},
                ]}, 1, 0
            ]}},
        }},
    ])
    findings.extend([
        QualityFinding("products_total", "info", product["total"], "non-deleted products"),
        QualityFinding("products_completed", "info", product["completed"], "eligible scrap denominator"),
        QualityFinding(
            "nok_without_defect_code",
            "warning",
            product["nokWithoutDefect"],
            "NOK status remains valid for scrap, but defect attribution is unavailable",
        ),
        QualityFinding(
            "ok_with_defect_code",
            "warning",
            product["okWithDefect"],
            "defect attribution exists although final product status is OK",
        ),
    ])

    shift = _single_group(db, "workshifts", [
        {"$match": {"deleted": False}},
        {"$group": {
            "_id": None,
            "total": {"$sum": 1},
            "observed": {"$sum": {"$cond": [
                {"$or": [
                    {"$gt": ["$created", 0]},
                    {"$gt": ["$finished", 0]},
                    {"$gt": [{"$size": "$downtimes"}, 0]},
                ]}, 1, 0
            ]}},
            "badShiftNumber": {"$sum": {"$cond": [
                {"$not": [{"$in": ["$shiftNumber", [1, 2, 3]]}]}, 1, 0
            ]}},
            "badTimeOrder": {"$sum": {"$cond": [
                {"$lte": ["$endedAt", "$startedAt"]}, 1, 0
            ]}},
            "nonPositiveExpected": {"$sum": {"$cond": [
                {"$or": [
                    {"$lte": ["$expectedCreatingOutput", 0]},
                    {"$lte": ["$expectedPackingOutput", 0]},
                ]}, 1, 0
            ]}},
        }},
    ])
    scheduled_only = shift["total"] - shift["observed"]
    findings.extend([
        QualityFinding("workshifts_total", "info", shift["total"], "non-deleted workshifts"),
        QualityFinding(
            "workshifts_observed",
            "info",
            shift["observed"],
            "shifts with production or downtime evidence",
        ),
        QualityFinding(
            "workshifts_scheduled_only",
            "warning",
            scheduled_only,
            "excluded from default shift comparisons until completion is confirmed",
        ),
        QualityFinding(
            "invalid_shift_numbers",
            "error" if shift["badShiftNumber"] else "info",
            shift["badShiftNumber"],
            "shiftNumber must be 1, 2, or 3",
        ),
        QualityFinding(
            "invalid_shift_time_order",
            "error" if shift["badTimeOrder"] else "info",
            shift["badTimeOrder"],
            "endedAt must be later than startedAt",
        ),
        QualityFinding(
            "non_positive_shift_targets",
            "warning" if shift["nonPositiveExpected"] else "info",
            shift["nonPositiveExpected"],
            "fulfillment requires a positive expected output",
        ),
    ])

    step = _single_group(db, "products.steps", [
        {"$match": {"deleted": False}},
        {"$group": {
            "_id": None,
            "total": {"$sum": 1},
            "withHistory": {"$sum": {"$cond": [
                {"$isArray": "$stepData"}, 1, 0
            ]}},
            "eligibleFpy": {"$sum": {"$cond": [
                {"$and": [
                    {"$gt": [{"$size": {"$ifNull": ["$stepData", []]}}, 0]},
                    {"$ne": [{"$arrayElemAt": ["$stepData.skipped", 0]}, True]},
                    {"$eq": [
                        {"$type": {"$arrayElemAt": ["$stepData.status", 0]}},
                        "bool",
                    ]},
                ]}, 1, 0
            ]}},
            "retried": {"$sum": {"$cond": [
                {"$gt": [{"$size": {"$ifNull": ["$stepData", []]}}, 1]}, 1, 0
            ]}},
            "completeCycle": {"$sum": {"$cond": [
                {"$and": [
                    {"$ne": [{"$type": "$lastData.startAt"}, "missing"]},
                    {"$ne": [{"$type": "$lastData.endAt"}, "missing"]},
                ]}, 1, 0
            ]}},
            "negativeCycle": {"$sum": {"$cond": [
                {"$lt": ["$lastData.endAt", "$lastData.startAt"]}, 1, 0
            ]}},
            "overShiftCycle": {"$sum": {"$cond": [
                {"$gt": [
                    {"$subtract": ["$lastData.endAt", "$lastData.startAt"]},
                    8 * 60 * 60 * 1000,
                ]}, 1, 0
            ]}},
        }},
    ])
    findings.extend([
        QualityFinding("steps_total", "info", step["total"], "non-deleted step instances"),
        QualityFinding("steps_with_history", "info", step["withHistory"], "steps with attempt history"),
        QualityFinding("steps_eligible_fpy", "info", step["eligibleFpy"], "recorded first attempts"),
        QualityFinding("steps_retried", "info", step["retried"], "steps with more than one attempt"),
        QualityFinding("steps_complete_cycle", "info", step["completeCycle"], "steps with cycle timestamps"),
        QualityFinding(
            "negative_cycle_time",
            "warning",
            step["negativeCycle"],
            "excluded from operational cycle-time KPI",
        ),
        QualityFinding(
            "cycle_time_over_shift",
            "warning",
            step["overShiftCycle"],
            "retained as quality exceptions; excluded from operational cycle-time KPI",
        ),
    ])

    station_ids = set(db["stations"].distinct("_id", {"deleted": False}))
    line_ids = set(db["lines"].distinct("_id", {"deleted": False}))
    product_station_ids = set(db["products"].distinct("createdFrom", {"deleted": False}))
    step_station_ids = set(db["products.steps"].distinct(
        "lastData.createdFrom",
        {"deleted": False, "lastData.createdFrom": {"$exists": True}},
    ))
    shift_line_ids = set(db["workshifts"].distinct("line.$id", {"deleted": False}))
    findings.extend([
        QualityFinding(
            "orphan_product_station_ids",
            "warning",
            len(product_station_ids - station_ids),
            "distinct product.createdFrom station ids missing from stations",
        ),
        QualityFinding(
            "orphan_step_station_ids",
            "warning",
            len(step_station_ids - station_ids),
            "distinct lastData.createdFrom station ids missing from stations",
        ),
        QualityFinding(
            "orphan_shift_line_ids",
            "error" if shift_line_ids - line_ids else "info",
            len(shift_line_ids - line_ids),
            "distinct workshift line ids missing from lines",
        ),
    ])

    product_codes = set(db["products"].distinct(
        "productDefect.defectCode",
        {"deleted": False, "productDefect.defectCode": {"$exists": True}},
    ))
    known_codes = set(db["defectcode"].distinct(
        "code",
        {"deleted": False, "entityType": "product"},
    ))
    findings.append(QualityFinding(
        "unknown_product_defect_codes",
        "warning",
        len(product_codes - known_codes),
        "distinct used product defect codes absent from the active codebook",
    ))

    return QualityReport(
        ok=not any(finding.severity == "error" for finding in findings),
        findings=findings,
    )
