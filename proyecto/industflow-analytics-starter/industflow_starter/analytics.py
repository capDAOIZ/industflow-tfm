"""Extensible, read-only analytics tool engine."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from bson import ObjectId
from pymongo import DESCENDING
from pymongo.database import Database

from .config import get_settings
from .domain import MAX_OPERATIONAL_CYCLE_SECONDS
from .workforce import (
    EVENTS_COLLECTION as WORKFORCE_EVENTS_COLLECTION,
    INTERVENTIONS_COLLECTION,
    NON_CAUSALITY_WARNING,
)


MAX_RESULT_LIMIT = 100
MAX_DATE_RANGE_DAYS = 366
FORBIDDEN_STAGES = {"$out", "$merge"}


class AnalyticsInputError(ValueError):
    """Raised when analytics tool arguments violate their contract."""


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, str]


@dataclass(frozen=True)
class ToolResult:
    tool: str
    parameters: dict[str, Any]
    rows: list[dict[str, Any]]
    evidence: dict[str, Any]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


ToolFunction = Callable[[Database, dict[str, Any]], ToolResult]


def _parse_datetime(value: Any, name: str) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise AnalyticsInputError(f"{name} must be ISO-8601") from exc
    else:
        raise AnalyticsInputError(f"{name} must be an ISO-8601 string")
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def normalize_common_parameters(raw: dict[str, Any]) -> dict[str, Any]:
    start = _parse_datetime(raw.get("start"), "start")
    end = _parse_datetime(raw.get("end"), "end")
    if start and end:
        if end <= start:
            raise AnalyticsInputError("end must be later than start")
        if (end - start).days > MAX_DATE_RANGE_DAYS:
            raise AnalyticsInputError(
                f"date range cannot exceed {MAX_DATE_RANGE_DAYS} days"
            )
    try:
        limit = int(raw.get("limit", 20))
    except (TypeError, ValueError) as exc:
        raise AnalyticsInputError("limit must be an integer") from exc
    if not 1 <= limit <= MAX_RESULT_LIMIT:
        raise AnalyticsInputError(f"limit must be between 1 and {MAX_RESULT_LIMIT}")
    return {**raw, "start": start, "end": end, "limit": limit}


def date_filter(field: str, start: datetime | None, end: datetime | None) -> dict[str, Any]:
    bounds: dict[str, Any] = {}
    if start:
        bounds["$gte"] = start
    if end:
        bounds["$lt"] = end
    return {field: bounds} if bounds else {}


def object_id(value: Any, name: str) -> ObjectId | None:
    if value in (None, ""):
        return None
    try:
        return ObjectId(str(value))
    except Exception as exc:
        raise AnalyticsInputError(f"{name} must be a valid ObjectId") from exc


def positive_int(value: Any, name: str, default: int, maximum: int = 100000) -> int:
    try:
        parsed = int(default if value in (None, "") else value)
    except (TypeError, ValueError) as exc:
        raise AnalyticsInputError(f"{name} must be an integer") from exc
    if not 1 <= parsed <= maximum:
        raise AnalyticsInputError(f"{name} must be between 1 and {maximum}")
    return parsed


def add_step_filters(match: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Apply optional drill-down filters shared by step analytics tools."""
    step_name = params.get("step_name")
    station_id = object_id(params.get("station_id"), "station_id")
    if step_name not in (None, ""):
        if not isinstance(step_name, str):
            raise AnalyticsInputError("step_name must be a string")
        match["persistedStepDefinition.name"] = step_name
    if station_id:
        match["lastData.createdFrom"] = station_id
    return {**params, "step_name": step_name, "station_id": station_id}


def add_product_step_filter(db: Database, match: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Restrict step analytics to steps linked from one exact product type."""
    product_type = params.get("product_type")
    if product_type in (None, ""):
        return {**params, "product_type": None}
    if not isinstance(product_type, str):
        raise AnalyticsInputError("product_type must be a string")
    step_ids: list[ObjectId] = []
    for product in db["products"].find(
        {"deleted": False, "abas": product_type},
        {"steps": 1},
    ):
        step_ids.extend(value for value in product.get("steps", []) if isinstance(value, ObjectId))
        if len(step_ids) > 100000:
            raise AnalyticsInputError("product filter selects too many steps")
    match["_id"] = {"$in": step_ids}
    return {**params, "product_type": product_type}


def validate_read_only_pipeline(pipeline: list[dict[str, Any]]) -> None:
    """Reject write stages anywhere in a generated aggregation pipeline."""
    def walk(value: Any) -> None:
        if isinstance(value, dict):
            forbidden = FORBIDDEN_STAGES.intersection(value)
            if forbidden:
                raise AnalyticsInputError(
                    f"write stage is forbidden: {sorted(forbidden)[0]}"
                )
            for nested in value.values():
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)

    walk(pipeline)


def execute_pipeline(
    db: Database,
    collection: str,
    pipeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    validate_read_only_pipeline(pipeline)
    return list(db[collection].aggregate(
        pipeline,
        allowDiskUse=True,
        maxTimeMS=get_settings().query_timeout_ms,
    ))


def _result(
    tool: str,
    params: dict[str, Any],
    rows: list[dict[str, Any]],
    collection: str,
    grain: str,
    warnings: list[str] | None = None,
) -> ToolResult:
    return ToolResult(
        tool=tool,
        parameters=params,
        rows=rows,
        evidence={
            "collection": collection,
            "grain": grain,
            "rowCount": len(rows),
            "readOnly": True,
        },
        warnings=warnings or [],
    )


def production_loss_ranking(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "defect_code")
    dimensions = {
        "defect_code": "$productDefect.defectCode",
        "product_type": "$abas",
        "creation_station": "$createdFrom",
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    match = {
        "deleted": False,
        "done": True,
        "status": False,
        **date_filter("createdAt", params["start"], params["end"]),
    }
    product_type = params.get("product_type")
    if product_type not in (None, ""):
        if not isinstance(product_type, str):
            raise AnalyticsInputError("product_type must be a string")
        match["abas"] = product_type
    pipeline = [
        {"$match": match},
        {"$group": {"_id": dimensions[dimension], "lossCount": {"$sum": 1}}},
        {"$setWindowFields": {
            "output": {"totalLoss": {"$sum": "$lossCount", "window": {}}},
        }},
        {"$project": {
            "_id": 0,
            "dimension": dimension,
            "key": {"$ifNull": ["$_id", "UNATTRIBUTED"]},
            "lossCount": 1,
            "shareOfLoss": {"$divide": ["$lossCount", "$totalLoss"]},
        }},
        {"$sort": {"lossCount": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    rows = execute_pipeline(db, "products", pipeline)
    return _result(
        "production_loss_ranking",
        {**params, "product_type": product_type},
        rows,
        "products",
        "completed NOK product grouped by selected dimension",
        ["Defect-code ranking includes UNATTRIBUTED NOK products."],
    )


def shift_performance(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    line_id = object_id(params.get("line_id"), "line_id")
    shift_number = params.get("shift_number")
    if shift_number not in (None, ""):
        shift_number = positive_int(shift_number, "shift_number", 1, 3)
    match: dict[str, Any] = {
        "deleted": False,
        "expectedCreatingOutput": {"$gt": 0},
        "expectedPackingOutput": {"$gt": 0},
        "$or": [
            {"created": {"$gt": 0}},
            {"finished": {"$gt": 0}},
            {"downtimes.0": {"$exists": True}},
        ],
        **date_filter("startedAt", params["start"], params["end"]),
    }
    if line_id:
        match["line.$id"] = line_id
    if shift_number:
        match["shiftNumber"] = shift_number
    pipeline = [
        {"$match": match},
        {"$project": {
            "_id": 0,
            "lineId": "$line.$id",
            "startedAt": 1,
            "shiftNumber": 1,
            "created": 1,
            "finished": 1,
            "expectedCreatingOutput": 1,
            "expectedPackingOutput": 1,
            "creatingFulfillment": {"$cond": [
                {"$gt": ["$expectedCreatingOutput", 0]},
                {"$divide": ["$created", "$expectedCreatingOutput"]},
                None,
            ]},
            "packingFulfillment": {"$cond": [
                {"$gt": ["$expectedPackingOutput", 0]},
                {"$divide": ["$finished", "$expectedPackingOutput"]},
                None,
            ]},
            "downtimeMinutes": {"$sum": {"$map": {
                "input": {"$filter": {
                    "input": "$downtimes",
                    "as": "d",
                    "cond": {"$and": [
                        {"$ne": ["$$d.cancelled", True]},
                        {"$gt": [
                            {"$add": [
                                {"$multiply": [
                                    {"$subtract": ["$$d.endHour", "$$d.startHour"]}, 60
                                ]},
                                {"$subtract": ["$$d.endMinute", "$$d.startMinute"]},
                            ]},
                            0,
                        ]},
                        {"$lte": [
                            {"$add": [
                                {"$multiply": [
                                    {"$subtract": ["$$d.endHour", "$$d.startHour"]}, 60
                                ]},
                                {"$subtract": ["$$d.endMinute", "$$d.startMinute"]},
                            ]},
                            "$shiftTime",
                        ]},
                    ]},
                }},
                "as": "d",
                "in": {"$add": [
                    {"$multiply": [{"$subtract": ["$$d.endHour", "$$d.startHour"]}, 60]},
                    {"$subtract": ["$$d.endMinute", "$$d.startMinute"]},
                ]},
            }}},
        }},
        {"$sort": {
            "creatingFulfillment": 1,
            "startedAt": -1,
            "lineId": 1,
            "shiftNumber": 1,
        }},
        {"$limit": params["limit"]},
    ]
    rows = execute_pipeline(db, "workshifts", pipeline)
    return _result(
        "shift_performance",
        {**params, "line_id": line_id, "shift_number": shift_number},
        rows,
        "workshifts",
        "observed line shift",
        ["Scheduled-only shifts are excluded."],
    )


def first_pass_yield(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "step_station")
    dimensions = {
        "step": "$persistedStepDefinition.name",
        "station": "$lastData.createdFrom",
        "step_station": {"step": "$persistedStepDefinition.name", "station": "$lastData.createdFrom"},
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    min_samples = positive_int(params.get("min_samples"), "min_samples", 20)
    match = {
        "deleted": False, "done": True, "stepData.0": {"$exists": True},
        **date_filter("createdAt", params["start"], params["end"]),
    }
    params = add_step_filters(match, params)
    params = add_product_step_filter(db, match, params)
    pipeline = [
        {"$match": match},
        {"$project": {
            "key": dimensions[dimension],
            "firstPass": {"$and": [{"$eq": ["$status", True]}, {"$eq": [{"$size": "$stepData"}, 1]}]},
        }},
        {"$group": {
            "_id": "$key", "samples": {"$sum": 1},
            "firstPassCount": {"$sum": {"$cond": ["$firstPass", 1, 0]}},
        }},
        {"$match": {"samples": {"$gte": min_samples}}},
        {"$project": {
            "_id": 0, "key": "$_id", "samples": 1, "firstPassCount": 1,
            "firstPassYield": {"$divide": ["$firstPassCount", "$samples"]},
        }},
        {"$sort": {"firstPassYield": 1, "samples": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    return _result(
        "first_pass_yield", {**params, "dimension": dimension, "min_samples": min_samples},
        execute_pipeline(db, "products.steps", pipeline), "products.steps",
        "completed step correct on its first recorded attempt",
        ["First-pass yield uses recorded attempts and does not prove process capability."],
    )


def production_output(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "product_type")
    dimensions = {
        "product_type": "$abas", "creation_station": "$createdFrom",
        "outcome": {"$cond": ["$status", "OK", "NOK"]},
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    match = {
        "deleted": False, "done": True,
        **date_filter("createdAt", params["start"], params["end"]),
    }
    product_type = params.get("product_type")
    if product_type not in (None, ""):
        if not isinstance(product_type, str):
            raise AnalyticsInputError("product_type must be a string")
        match["abas"] = product_type
    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": dimensions[dimension], "completedProducts": {"$sum": 1},
            "okProducts": {"$sum": {"$cond": ["$status", 1, 0]}},
        }},
        {"$project": {
            "_id": 0, "key": "$_id", "completedProducts": 1, "okProducts": 1,
            "okRate": {"$divide": ["$okProducts", "$completedProducts"]},
        }},
        {"$sort": {"completedProducts": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    return _result(
        "production_output", {**params, "dimension": dimension, "product_type": product_type},
        execute_pipeline(db, "products", pipeline), "products",
        "completed products grouped by selected dimension",
    )


def downtime_proxy(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "line_shift")
    dimensions = {
        "line": "$line.$id", "shift": "$shiftNumber",
        "line_shift": {"line": "$line.$id", "shift": "$shiftNumber"},
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    line_id = object_id(params.get("line_id"), "line_id")
    shift_number = params.get("shift_number")
    if shift_number not in (None, ""):
        shift_number = positive_int(shift_number, "shift_number", 1, 3)
    match = {"deleted": False, **date_filter("startedAt", params["start"], params["end"])}
    if line_id:
        match["line.$id"] = line_id
    if shift_number:
        match["shiftNumber"] = shift_number
    duration = {"$add": [
        {"$multiply": [{"$subtract": ["$$d.endHour", "$$d.startHour"]}, 60]},
        {"$subtract": ["$$d.endMinute", "$$d.startMinute"]},
    ]}
    pipeline = [
        {"$match": match},
        {"$project": {
            "key": dimensions[dimension],
            "minutes": {"$sum": {"$map": {
                "input": {"$filter": {
                    "input": {"$ifNull": ["$downtimes", []]}, "as": "d",
                    "cond": {"$and": [{"$ne": ["$$d.cancelled", True]}, {"$gt": [duration, 0]}]},
                }},
                "as": "d", "in": duration,
            }}},
        }},
        {"$group": {
            "_id": "$key", "observedShifts": {"$sum": 1},
            "downtimeProxyMinutes": {"$sum": "$minutes"},
        }},
        {"$project": {
            "_id": 0, "key": "$_id", "observedShifts": 1, "downtimeProxyMinutes": 1,
            "averageDowntimeProxyMinutes": {"$divide": ["$downtimeProxyMinutes", "$observedShifts"]},
        }},
        {"$sort": {"downtimeProxyMinutes": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    return _result(
        "downtime_proxy",
        {**params, "dimension": dimension, "line_id": line_id, "shift_number": shift_number},
        execute_pipeline(db, "workshifts", pipeline), "workshifts",
        "recorded downtime intervals grouped as a downtime proxy",
        ["Downtime proxy is an estimate from recorded shift intervals, not a direct machine-state measurement."],
    )


def step_failure_ranking(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "step")
    dimensions = {
        "step": "$persistedStepDefinition.name",
        "station": "$lastData.createdFrom",
        "step_station": {
            "step": "$persistedStepDefinition.name",
            "station": "$lastData.createdFrom",
        },
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    match = {
        "deleted": False,
        "done": True,
        "status": False,
        **date_filter("createdAt", params["start"], params["end"]),
    }
    params = add_step_filters(match, params)
    params = add_product_step_filter(db, match, params)
    pipeline = [
        {"$match": match},
        {"$group": {"_id": dimensions[dimension], "failedSteps": {"$sum": 1}}},
        {"$sort": {"failedSteps": -1, "_id": 1}},
        {"$limit": params["limit"]},
        {"$project": {"_id": 0, "key": "$_id", "failedSteps": 1}},
    ]
    rows = execute_pipeline(db, "products.steps", pipeline)
    return _result(
        "step_failure_ranking",
        params,
        rows,
        "products.steps",
        "completed NOK step grouped by selected dimension",
    )


def step_rework_rate(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "step")
    dimensions = {
        "step": "$persistedStepDefinition.name",
        "station": "$lastData.createdFrom",
        "step_station": {
            "step": "$persistedStepDefinition.name",
            "station": "$lastData.createdFrom",
        },
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    min_samples = positive_int(params.get("min_samples"), "min_samples", 20)
    match = {
        "deleted": False,
        "stepData.0": {"$exists": True},
        **date_filter("createdAt", params["start"], params["end"]),
    }
    params = add_step_filters(match, params)
    params = add_product_step_filter(db, match, params)
    pipeline = [
        {"$match": match},
        {"$project": {
            "key": dimensions[dimension],
            "retried": {"$gt": [{"$size": "$stepData"}, 1]},
        }},
        {"$group": {
            "_id": "$key",
            "steps": {"$sum": 1},
            "retriedSteps": {"$sum": {"$cond": ["$retried", 1, 0]}},
        }},
        {"$match": {"steps": {"$gte": min_samples}}},
        {"$project": {
            "_id": 0,
            "key": "$_id",
            "steps": 1,
            "retriedSteps": 1,
            "reworkRate": {"$divide": ["$retriedSteps", "$steps"]},
        }},
        {"$sort": {"reworkRate": -1, "steps": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    rows = execute_pipeline(db, "products.steps", pipeline)
    return _result(
        "step_rework_rate",
        {**params, "min_samples": min_samples},
        rows,
        "products.steps",
        "step instance with attempt history grouped by selected dimension",
        ["A repeated attempt is a rework signal, not proof of a formal rework order."],
    )


def cycle_time_anomalies(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = normalize_common_parameters(raw)
    dimension = params.get("dimension", "step_station")
    dimensions = {
        "step": "$persistedStepDefinition.name",
        "station": "$lastData.createdFrom",
        "step_station": {
            "step": "$persistedStepDefinition.name",
            "station": "$lastData.createdFrom",
        },
    }
    if dimension not in dimensions:
        raise AnalyticsInputError(f"dimension must be one of {sorted(dimensions)}")
    min_samples = positive_int(params.get("min_samples"), "min_samples", 50)
    match = {
        "deleted": False,
        "lastData.startAt": {"$exists": True},
        "lastData.endAt": {"$exists": True},
        **date_filter("createdAt", params["start"], params["end"]),
        "$expr": {"$and": [
            {"$gte": ["$lastData.endAt", "$lastData.startAt"]},
            {"$lte": [
                {"$subtract": ["$lastData.endAt", "$lastData.startAt"]},
                MAX_OPERATIONAL_CYCLE_SECONDS * 1000,
            ]},
        ]},
    }
    params = add_step_filters(match, params)
    params = add_product_step_filter(db, match, params)
    pipeline = [
        {"$match": match},
        {"$project": {
            "key": dimensions[dimension],
            "durationSec": {"$divide": [
                {"$subtract": ["$lastData.endAt", "$lastData.startAt"]}, 1000
            ]},
        }},
        {"$group": {
            "_id": "$key",
            "samples": {"$sum": 1},
            "avgSec": {"$avg": "$durationSec"},
            "p50Sec": {"$median": {"input": "$durationSec", "method": "approximate"}},
            "p95Values": {"$percentile": {
                "input": "$durationSec", "p": [0.95], "method": "approximate"
            }},
        }},
        {"$set": {"p95Sec": {"$arrayElemAt": ["$p95Values", 0]}}},
        {"$match": {"samples": {"$gte": min_samples}, "p50Sec": {"$gt": 0}}},
        {"$project": {
            "_id": 0,
            "key": "$_id",
            "samples": 1,
            "avgSec": 1,
            "p50Sec": 1,
            "p95Sec": 1,
            "tailRatio": {"$divide": ["$p95Sec", "$p50Sec"]},
        }},
        {"$sort": {"tailRatio": -1, "samples": -1, "_id": 1}},
        {"$limit": params["limit"]},
    ]
    rows = execute_pipeline(db, "products.steps", pipeline)
    return _result(
        "cycle_time_anomalies",
        {**params, "min_samples": min_samples},
        rows,
        "products.steps",
        "operational latest step duration grouped by selected dimension",
        ["High tail ratio is a signal to investigate, not a demonstrated cause."],
    )


def _workforce_params(raw: dict[str, Any]) -> dict[str, Any]:
    params = normalize_common_parameters(raw)
    for name in ("operator_id", "step_name", "product_type"):
        value = params.get(name)
        if value not in (None, "") and not isinstance(value, str):
            raise AnalyticsInputError(f"{name} must be a string")
    params["station_id"] = object_id(params.get("station_id"), "station_id")
    params["min_operator_samples"] = positive_int(
        params.get("min_operator_samples"), "min_operator_samples", 30, 10000
    )
    params["min_context_samples"] = positive_int(
        params.get("min_context_samples"), "min_context_samples", 90, 100000
    )
    params["min_operators"] = positive_int(
        params.get("min_operators"), "min_operators", 3, 100
    )
    return params


def _workforce_match(params: dict[str, Any], include_operator: bool = True) -> dict[str, Any]:
    match: dict[str, Any] = {
        "synthetic": True,
        **date_filter("startedAt", params["start"], params["end"]),
    }
    if include_operator and params.get("operator_id"):
        match["operatorId"] = params["operator_id"]
    if params.get("station_id"):
        match["stationId"] = params["station_id"]
    if params.get("step_name"):
        match["stepName"] = params["step_name"]
    if params.get("product_type"):
        match["productType"] = params["product_type"]
    return match


def operator_context_performance(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = _workforce_params(raw)
    if WORKFORCE_EVENTS_COLLECTION not in db.list_collection_names():
        return _result(
            "operator_context_performance", params, [], WORKFORCE_EVENTS_COLLECTION,
            "synthetic operator context compared within step-station-product",
            ["No workforce context available.", NON_CAUSALITY_WARNING],
        )
    pipeline = [
        {"$match": _workforce_match(params, include_operator=False)},
        {"$set": {
            "durationSec": {"$divide": [{"$subtract": ["$endedAt", "$startedAt"]}, 1000]},
            "retried": {"$cond": [{"$gt": ["$attempts", 1]}, 1, 0]},
            "failed": {"$cond": [{"$eq": ["$status", False]}, 1, 0]},
        }},
        {"$group": {
            "_id": {
                "operatorId": "$operatorId", "stationId": "$stationId",
                "stepName": "$stepName", "productType": "$productType",
                "shiftNumber": "$shiftNumber",
            },
            "samples": {"$sum": 1},
            "retryRate": {"$avg": "$retried"},
            "failureRate": {"$avg": "$failed"},
            "medianCycleSec": {"$median": {"input": "$durationSec", "method": "approximate"}},
            "p95CycleSec": {"$percentile": {
                "input": "$durationSec", "p": [.95], "method": "approximate",
            }},
        }},
        {"$group": {
            "_id": {
                "stationId": "$_id.stationId", "stepName": "$_id.stepName",
                "productType": "$_id.productType", "shiftNumber": "$_id.shiftNumber",
            },
            "operators": {"$push": {
                "operatorId": "$_id.operatorId", "samples": "$samples",
                "retryRate": "$retryRate", "failureRate": "$failureRate",
                "medianCycleSec": "$medianCycleSec", "p95CycleSec": "$p95CycleSec",
            }},
            "contextSamples": {"$sum": "$samples"},
            "operatorCount": {"$sum": 1},
            "contextRetryRate": {"$avg": "$retryRate"},
            "contextFailureRate": {"$avg": "$failureRate"},
            "contextMedianCycleSec": {"$avg": "$medianCycleSec"},
        }},
        {"$unwind": "$operators"},
        {"$project": {
            "_id": 0, "operatorId": "$operators.operatorId",
            "stationId": "$_id.stationId", "stepName": "$_id.stepName",
            "productType": "$_id.productType", "shiftNumber": "$_id.shiftNumber",
            "samples": "$operators.samples",
            "contextSamples": 1, "operatorCount": 1,
            "retryRate": "$operators.retryRate", "failureRate": "$operators.failureRate",
            "medianCycleSec": "$operators.medianCycleSec",
            "p95CycleSec": "$operators.p95CycleSec",
            "contextRetryRate": 1, "contextFailureRate": 1, "contextMedianCycleSec": 1,
            "retryDelta": {"$subtract": ["$operators.retryRate", "$contextRetryRate"]},
            "failureDelta": {"$subtract": ["$operators.failureRate", "$contextFailureRate"]},
            "cycleRatio": {"$cond": [
                {"$gt": ["$contextMedianCycleSec", 0]},
                {"$divide": ["$operators.medianCycleSec", "$contextMedianCycleSec"]}, 1,
            ]},
        }},
        *([{"$match": {"operatorId": params["operator_id"]}}] if params.get("operator_id") else []),
        {"$set": {
            "sufficientEvidence": {"$and": [
                {"$gte": ["$samples", params["min_operator_samples"]]},
                {"$gte": ["$contextSamples", params["min_context_samples"]]},
                {"$gte": ["$operatorCount", params["min_operators"]]},
            ]},
            "signal": {"$or": [
                {"$gte": ["$retryDelta", .15]},
                {"$gte": ["$failureDelta", .15]},
                {"$gte": ["$cycleRatio", 1.15]},
            ]},
        }},
        {"$match": {"sufficientEvidence": True, "signal": True}},
        {"$sort": {"cycleRatio": -1, "retryDelta": -1, "failureDelta": -1}},
        {"$limit": params["limit"]},
    ]
    return _result(
        "operator_context_performance", params,
        execute_pipeline(db, WORKFORCE_EVENTS_COLLECTION, pipeline),
        WORKFORCE_EVENTS_COLLECTION,
        "synthetic operator compared only within equivalent step-station-product context",
        [NON_CAUSALITY_WARNING, "Global operator rankings are intentionally unavailable."],
    )


def operator_station_comparison(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = _workforce_params(raw)
    if WORKFORCE_EVENTS_COLLECTION not in db.list_collection_names():
        return _result(
            "operator_station_comparison", params, [], WORKFORCE_EVENTS_COLLECTION,
            "context signals classified across operator, station, and shift",
            ["No workforce context available.", NON_CAUSALITY_WARNING],
        )

    # Context-wide signals are detected independently. Otherwise, a station affecting
    # every operator equally would disappear from an operator-vs-peer comparison.
    group_pipeline = [
        {"$match": _workforce_match(params, include_operator=False)},
        {"$set": {
            "retried": {"$cond": [{"$gt": ["$attempts", 1]}, 1, 0]},
            "failed": {"$cond": [{"$eq": ["$status", False]}, 1, 0]},
        }},
        {"$group": {
            "_id": {
                "operatorId": "$operatorId", "stationId": "$stationId",
                "stepName": "$stepName", "productType": "$productType",
                "shiftNumber": "$shiftNumber",
            },
            "samples": {"$sum": 1},
            "retryRate": {"$avg": "$retried"},
            "failureRate": {"$avg": "$failed"},
        }},
        {"$group": {
            "_id": {
                "stationId": "$_id.stationId", "stepName": "$_id.stepName",
                "productType": "$_id.productType", "shiftNumber": "$_id.shiftNumber",
            },
            "samples": {"$sum": "$samples"},
            "retryRate": {"$avg": "$retryRate"},
            "failureRate": {"$avg": "$failureRate"},
            "operatorCount": {"$sum": 1},
            "affectedOperatorCount": {"$sum": {"$cond": [
                {"$or": [
                    {"$gte": ["$retryRate", .25]},
                    {"$gte": ["$failureRate", .25]},
                ]},
                1, 0,
            ]}},
        }},
        {"$project": {
            "_id": 0, "stationId": "$_id.stationId", "stepName": "$_id.stepName",
            "productType": "$_id.productType", "shiftNumber": "$_id.shiftNumber",
            "samples": 1, "retryRate": 1, "failureRate": 1,
            "operatorCount": 1, "affectedOperatorCount": 1,
        }},
        {"$match": {
            "samples": {"$gte": params["min_context_samples"]},
            "operatorCount": {"$gte": params["min_operators"]},
            "affectedOperatorCount": {"$gte": params["min_operators"]},
        }},
        {"$sort": {"retryRate": -1, "failureRate": -1}},
        {"$limit": params["limit"]},
    ]
    station_rows = execute_pipeline(db, WORKFORCE_EVENTS_COLLECTION, group_pipeline)
    station_keys = {
        (row["stationId"], row["stepName"], row.get("productType"), row.get("shiftNumber"))
        for row in station_rows
    }
    rows: list[dict[str, Any]] = [
        {
            **row,
            "classification": "station_wide",
            "sufficientEvidence": True,
            "contextSamples": row["samples"],
            "stationRetryRate": row["retryRate"],
        }
        for row in station_rows
    ]
    shift_pipeline = [
        {"$match": _workforce_match(params, include_operator=False)},
        {"$set": {
            "retried": {"$cond": [{"$gt": ["$attempts", 1]}, 1, 0]},
            "failed": {"$cond": [{"$eq": ["$status", False]}, 1, 0]},
        }},
        {"$group": {
            "_id": {
                "shiftNumber": "$shiftNumber", "stepName": "$stepName",
                "productType": "$productType",
            },
            "samples": {"$sum": 1}, "retryRate": {"$avg": "$retried"},
            "failureRate": {"$avg": "$failed"},
            "operators": {"$addToSet": "$operatorId"},
            "stations": {"$addToSet": "$stationId"},
        }},
        {"$project": {
            "_id": 0, "shiftNumber": "$_id.shiftNumber", "stepName": "$_id.stepName",
            "productType": "$_id.productType", "samples": 1, "retryRate": 1,
            "failureRate": 1, "operatorCount": {"$size": "$operators"},
            "stationCount": {"$size": "$stations"},
        }},
        {"$match": {
            "samples": {"$gte": params["min_context_samples"]},
            "operatorCount": {"$gte": params["min_operators"]},
            "stationCount": {"$gte": 2},
            "$or": [{"retryRate": {"$gte": .25}}, {"failureRate": {"$gte": .25}}],
        }},
        {"$sort": {"retryRate": -1, "failureRate": -1}},
        {"$limit": params["limit"]},
    ]
    shift_rows = execute_pipeline(db, WORKFORCE_EVENTS_COLLECTION, shift_pipeline)
    rows.extend({
        **row,
        "classification": "shift_wide",
        "sufficientEvidence": True,
        "contextSamples": row["samples"],
    } for row in shift_rows)

    base = operator_context_performance(db, {**raw, "limit": 100})
    for row in base.rows:
        key = (
            row["stationId"], row["stepName"], row.get("productType"),
            row.get("shiftNumber"),
        )
        if key in station_keys:
            continue
        rows.append({**row, "classification": "operator_specific"})
        if len(rows) >= params["limit"]:
            break
    return _result(
        "operator_station_comparison", params, rows[:params["limit"]],
        WORKFORCE_EVENTS_COLLECTION,
        "context signals classified across equivalent operator and station contexts",
        [NON_CAUSALITY_WARNING, "Global operator rankings are intentionally unavailable."],
    )


def intervention_follow_up(db: Database, raw: dict[str, Any]) -> ToolResult:
    params = _workforce_params(raw)
    if INTERVENTIONS_COLLECTION not in db.list_collection_names():
        return _result(
            "intervention_follow_up", params, [], INTERVENTIONS_COLLECTION,
            "synthetic before-after intervention comparison",
            ["No workforce interventions available.", NON_CAUSALITY_WARNING],
        )
    query: dict[str, Any] = {"synthetic": True}
    if params.get("operator_id"):
        query["operatorId"] = params["operator_id"]
    rows = []
    for intervention in db[INTERVENTIONS_COLLECTION].find(query).sort("occurredAt", DESCENDING).limit(params["limit"]):
        common = {
            "synthetic": True, "operatorId": intervention["operatorId"],
            "stepName": intervention.get("stepName"), "stationId": intervention.get("stationId"),
        }
        days = int(intervention.get("evaluationWindowDays", 14))
        at = intervention["occurredAt"]
        def metrics(match: dict[str, Any]) -> dict[str, Any]:
            events = list(db[WORKFORCE_EVENTS_COLLECTION].find(match, {"attempts": 1, "status": 1}))
            return {
                "samples": len(events),
                "retryRate": sum(int(e.get("attempts", 1) > 1) for e in events) / len(events) if events else 0,
                "failureRate": sum(not e.get("status", True) for e in events) / len(events) if events else 0,
            }
        before = metrics({**common, "startedAt": {"$gte": at - timedelta(days=days), "$lt": at}})
        after = metrics({**common, "startedAt": {"$gte": at, "$lt": at + timedelta(days=days)}})
        sufficient = before["samples"] >= 30 and after["samples"] >= 30
        delta = after["retryRate"] - before["retryRate"]
        outcome = "insufficient_evidence" if not sufficient else (
            "improved" if delta <= -.15 else "worsened" if delta >= .15 else "unchanged"
        )
        rows.append({
            "interventionId": str(intervention["_id"]), "operatorId": intervention["operatorId"],
            "stepName": intervention.get("stepName"), "stationId": intervention.get("stationId"),
            "occurredAt": at, "before": before, "after": after,
            "retryRateDelta": delta, "outcome": outcome, "sufficientEvidence": sufficient,
        })
    return _result(
        "intervention_follow_up", params, rows, INTERVENTIONS_COLLECTION,
        "synthetic comparable before-after intervention window", [NON_CAUSALITY_WARNING],
    )


def analytical_query(db: Database, raw: dict[str, Any]) -> ToolResult:
    """Compose approved analytics without accepting database query text."""
    from pydantic import ValidationError

    from .analytical_query import execute_analytical_plan

    try:
        result = execute_analytical_plan(db, raw)
    except (ValidationError, ValueError) as exc:
        raise AnalyticsInputError(str(exc)) from exc
    return ToolResult(
        tool="analytical_query",
        parameters=result["plan"],
        rows=result["rows"],
        evidence=result["evidence"],
        warnings=result["warnings"],
    )


TOOLS: dict[str, tuple[ToolDefinition, ToolFunction]] = {
    "analytical_query": (
        ToolDefinition(
            "analytical_query",
            "Safely compose an approved metric, grouping, filters, and optional previous-period comparison.",
            {
                "metric": "production_loss|shift_fulfillment|step_failures|rework_rate|cycle_time|operator_support|first_pass_yield|production_output|downtime_proxy",
                "group_by": "approved grouping",
                "start": "ISO date", "end": "ISO date", "comparison": "none|previous_period",
                "line_ref": "line name or ObjectId", "station_ref": "station name or ObjectId",
                "product_ref": "product name or code", "step_name": "operation name or code",
                "shift_number": "1-3",
                "min_samples": "positive integer", "limit": "1-100",
            },
        ),
        analytical_query,
    ),
    "production_loss_ranking": (
        ToolDefinition(
            "production_loss_ranking",
            "Rank completed NOK products by defect code, product type, or creation station.",
            {"dimension": "defect_code|product_type|creation_station", "start": "ISO date",
             "end": "ISO date", "product_type": "exact product type", "limit": "1-100"},
        ),
        production_loss_ranking,
    ),
    "shift_performance": (
        ToolDefinition(
            "shift_performance",
            "Compare observed shifts by creating and packing fulfillment.",
            {"start": "ISO date", "end": "ISO date", "line_id": "ObjectId",
             "shift_number": "1-3", "limit": "1-100"},
        ),
        shift_performance,
    ),
    "first_pass_yield": (
        ToolDefinition(
            "first_pass_yield",
            "Compare correct-first-attempt rates by step, station, or step-station pair.",
            {"dimension": "step|station|step_station", "start": "ISO date", "end": "ISO date",
             "step_name": "exact step name", "station_id": "ObjectId",
             "product_type": "exact product type", "min_samples": "positive integer", "limit": "1-100"},
        ), first_pass_yield,
    ),
    "production_output": (
        ToolDefinition(
            "production_output",
            "Count completed production by product type, creation station, or outcome.",
            {"dimension": "product_type|creation_station|outcome", "start": "ISO date",
             "end": "ISO date", "product_type": "exact product type", "limit": "1-100"},
        ), production_output,
    ),
    "downtime_proxy": (
        ToolDefinition(
            "downtime_proxy",
            "Estimate downtime from recorded shift downtime intervals by line or shift.",
            {"dimension": "line|shift|line_shift", "start": "ISO date", "end": "ISO date",
             "line_id": "ObjectId", "shift_number": "1-3", "limit": "1-100"},
        ), downtime_proxy,
    ),
    "step_failure_ranking": (
        ToolDefinition(
            "step_failure_ranking",
            "Rank completed NOK steps by step, station, or step-station pair.",
            {"dimension": "step|station|step_station", "start": "ISO date",
             "end": "ISO date", "step_name": "exact step name",
             "station_id": "ObjectId", "product_type": "exact product type", "limit": "1-100"},
        ),
        step_failure_ranking,
    ),
    "step_rework_rate": (
        ToolDefinition(
            "step_rework_rate",
            "Rank repeated-attempt rates by step, station, or step-station pair.",
            {"dimension": "step|station|step_station", "start": "ISO date",
             "end": "ISO date", "step_name": "exact step name",
             "station_id": "ObjectId", "product_type": "exact product type",
             "min_samples": "positive integer", "limit": "1-100"},
        ),
        step_rework_rate,
    ),
    "cycle_time_anomalies": (
        ToolDefinition(
            "cycle_time_anomalies",
            "Rank long-tail operational cycle-time groups using p95/p50.",
            {"dimension": "step|station|step_station", "start": "ISO date",
             "end": "ISO date", "step_name": "exact step name",
             "station_id": "ObjectId", "product_type": "exact product type",
             "min_samples": "positive integer", "limit": "1-100"},
        ),
        cycle_time_anomalies,
    ),
    "operator_context_performance": (
        ToolDefinition(
            "operator_context_performance",
            "Identify synthetic operator support signals within equivalent contexts; never ranks people.",
            {"operator_id": "anonymous operator id", "station_id": "ObjectId",
             "step_name": "exact step name", "product_type": "exact product type",
             "start": "ISO date", "end": "ISO date",
             "min_operator_samples": "positive integer", "min_context_samples": "positive integer",
             "min_operators": "positive integer", "limit": "1-100"},
        ), operator_context_performance,
    ),
    "operator_station_comparison": (
        ToolDefinition(
            "operator_station_comparison",
            "Classify synthetic support signals as operator-specific or station-wide.",
            {"operator_id": "anonymous operator id", "station_id": "ObjectId",
             "step_name": "exact step name", "product_type": "exact product type",
             "start": "ISO date", "end": "ISO date",
             "min_operator_samples": "positive integer", "min_context_samples": "positive integer",
             "min_operators": "positive integer", "limit": "1-100"},
        ), operator_station_comparison,
    ),
    "intervention_follow_up": (
        ToolDefinition(
            "intervention_follow_up",
            "Compare synthetic support intervention outcomes before and after the intervention.",
            {"operator_id": "anonymous operator id", "station_id": "ObjectId",
             "step_name": "exact step name", "product_type": "exact product type",
             "start": "ISO date", "end": "ISO date",
             "min_operator_samples": "positive integer", "min_context_samples": "positive integer",
             "min_operators": "positive integer", "limit": "1-100"},
        ), intervention_follow_up,
    ),
}


def list_tools() -> list[dict[str, Any]]:
    return [asdict(definition) for definition, _ in TOOLS.values()]


def run_tool(db: Database, name: str, parameters: dict[str, Any] | None = None) -> ToolResult:
    if name not in TOOLS:
        raise AnalyticsInputError(f"unknown tool: {name}")
    definition, function = TOOLS[name]
    supplied = parameters or {}
    unknown = sorted(set(supplied) - set(definition.parameters))
    if unknown:
        raise AnalyticsInputError(f"unknown parameters for {name}: {unknown}")
    return function(db, supplied)
