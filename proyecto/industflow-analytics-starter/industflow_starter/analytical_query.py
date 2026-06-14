"""Safe composition of approved analytics from open natural-language requests."""
from __future__ import annotations

import re
import unicodedata
import json
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Literal

from bson import ObjectId
from pydantic import BaseModel, Field
from pymongo.database import Database


CONTRACT_VERSION = "analytical_query_plan_v1"
METRIC_TO_TOOL = {
    "production_loss": "production_loss_ranking",
    "shift_fulfillment": "shift_performance",
    "step_failures": "step_failure_ranking",
    "rework_rate": "step_rework_rate",
    "cycle_time": "cycle_time_anomalies",
    "operator_support": "operator_context_performance",
    "first_pass_yield": "first_pass_yield",
    "production_output": "production_output",
    "downtime_proxy": "downtime_proxy",
}
METRIC_GROUPS = {
    "production_loss": {"defect_code", "product_type", "creation_station"},
    "shift_fulfillment": {"shift"},
    "step_failures": {"step", "station", "step_station"},
    "rework_rate": {"step", "station", "step_station"},
    "cycle_time": {"step", "station", "step_station"},
    "operator_support": {"operator_context"},
    "first_pass_yield": {"step", "station", "step_station"},
    "production_output": {"product_type", "creation_station", "outcome"},
    "downtime_proxy": {"line", "shift", "line_shift"},
}
DEFAULT_GROUP = {
    "production_loss": "defect_code",
    "shift_fulfillment": "shift",
    "step_failures": "step_station",
    "rework_rate": "step_station",
    "cycle_time": "step_station",
    "operator_support": "operator_context",
    "first_pass_yield": "step_station",
    "production_output": "product_type",
    "downtime_proxy": "line_shift",
}


class AnalyticalQueryPlan(BaseModel):
    contract_version: Literal["analytical_query_plan_v1"] = CONTRACT_VERSION
    metric: Literal[
        "production_loss", "shift_fulfillment", "step_failures",
        "rework_rate", "cycle_time", "operator_support",
        "first_pass_yield", "production_output", "downtime_proxy",
    ]
    group_by: Literal[
        "defect_code", "product_type", "creation_station", "shift",
        "step", "station", "step_station", "operator_context",
        "outcome", "line", "line_shift",
    ] | None = None
    start: datetime | None = None
    end: datetime | None = None
    comparison: Literal["none", "previous_period"] = "none"
    line_ref: str | None = None
    station_ref: str | None = None
    product_ref: str | None = None
    step_name: str | None = None
    shift_number: int | None = Field(default=None, ge=1, le=3)
    min_samples: int = Field(default=20, ge=1, le=100000)
    limit: int = Field(default=10, ge=1, le=100)


class AnalyticalResolution(BaseModel):
    plan: AnalyticalQueryPlan | None = None
    clarification_needed: bool = False
    clarification_question: str | None = None


def _plain(text: str) -> str:
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(character)
    )


def _metric(text: str) -> str | None:
    if (
        any(value in text for value in ("shift", "turno"))
        and any(value in text for value in ("performance", "rendimiento", "output", "produccion", "cumplimiento"))
    ):
        return "shift_fulfillment"
    phrases = (
        ("production_loss", ("production loss", "lost production", "scrap", "defect", "merma", "perdida", "defecto")),
        ("step_failures", ("failure", "failed", "fallo", "falla", "nok")),
        ("rework_rate", ("rework", "retry", "repeated attempt", "work repeated", "second attempt", "redo operation", "retrabajo", "reintento", "repetid")),
        ("cycle_time", ("cycle time", "slow cycle", "duration", "unstable operation", "unusually slow", "long duration tail", "tiempo de ciclo", "ciclo lento", "duracion")),
        ("shift_fulfillment", ("shift performance", "shift output", "shift fulfillment", "rendimiento de turno", "produccion del turno", "cumplimiento")),
        ("operator_support", ("operator support", "workforce context", "apoyo al operador", "contexto laboral")),
        ("first_pass_yield", ("first pass yield", "first-pass yield", "right first time", "first attempt", "initial attempt", "primer intento", "a la primera", "fpy")),
        ("downtime_proxy", ("downtime", "production stop", "inactive time", "inactive line", "recorded production downtime", "tiempo de parada", "tiempo registrado de parada", "paradas", "inactividad")),
        ("production_output", ("production output", "completed production", "production volume", "manufacturing volume", "completed products", "finished product count", "volumen de produccion", "produccion completada", "productos terminados")),
    )
    for name, aliases in phrases:
        if any(alias in text for alias in aliases):
            return name
    return None


def _period(text: str, now: datetime) -> tuple[datetime | None, datetime | None]:
    if "last week" in text or "ultima semana" in text or "semana pasada" in text:
        return now - timedelta(days=7), now
    if "last 30 days" in text or "ultimos 30 dias" in text:
        return now - timedelta(days=30), now
    if "this month" in text or "este mes" in text:
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0), now
    if "last month" in text or "previous month" in text or "mes pasado" in text or "mes anterior" in text:
        current_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        previous_end = current_start
        previous_start = (current_start - timedelta(days=1)).replace(day=1)
        return previous_start, previous_end
    dates = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", text)
    if dates:
        start = datetime.fromisoformat(dates[0])
        end = datetime.fromisoformat(dates[1]) if len(dates) > 1 else None
        return start, end
    return None, None


def resolve_analytical_question(
    question: str,
    context: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> AnalyticalResolution:
    """Resolve composable analytics without creating database query text."""
    text = _plain(question)
    context = context or {}
    previous = context.get("lastParameters", {}) if context.get("lastIntent") == "analytical_query" else {}
    explicit_metric = _metric(text)
    metric = explicit_metric or previous.get("metric")
    if explicit_metric:
        previous = {}
    if not metric and re.search(r"\b(performance|rendimiento)\b", text):
        return AnalyticalResolution(
            clarification_needed=True,
            clarification_question=(
                "By performance, do you mean shift output, failures, rework, or cycle time?"
                if not any(word in text for word in ("que", "cual", "rendimiento"))
                else "Por rendimiento, ¿te refieres a producción del turno, fallos, retrabajo o tiempo de ciclo?"
            ),
        )
    if not metric:
        return AnalyticalResolution()

    group_by = previous.get("group_by")
    group_phrases = (
        ("step_station", ("by operation and station", "by step and station", "por operacion y estacion", "por paso y estacion")),
        ("creation_station", ("losses by station", "scrap by station", "perdidas por estacion", "mermas por estacion")),
        ("product_type", ("by product", "por producto")),
        ("defect_code", ("by defect", "por defecto")),
        ("station", ("by station", "which station", "por estacion", "que estacion")),
        ("step", ("by operation", "which operation", "by step", "which step", "por operacion", "que operacion", "por paso", "que paso")),
        ("line_shift", ("by line and shift", "por linea y turno")),
        ("line", ("by line", "por linea")),
        ("shift", ("by shift", "por turno")),
        ("outcome", ("by outcome", "por resultado")),
    )
    for candidate, aliases in group_phrases:
        if any(alias in text for alias in aliases):
            group_by = candidate
            break
    group_by = group_by or DEFAULT_GROUP[metric]
    if group_by not in METRIC_GROUPS[metric]:
        if metric == "production_loss" and group_by == "station":
            group_by = "creation_station"
        else:
            return AnalyticalResolution(
                clarification_needed=True,
                clarification_question="That grouping is not available for the selected metric.",
            )

    shift_match = re.search(r"\b(?:shift|turno)\s*(?:number|numero)?\s*([1-3])\b", text)
    entity_suffix = r"([0-9a-f]{24}|[0-9]+|[a-z]+_[a-z0-9_]+)"
    line_match = re.search(rf"\b(?:line|linea)\s*[_ -]?{entity_suffix}\b", text)
    station_match = re.search(rf"\b(?:station|estacion)\s*[_ -]?{entity_suffix}\b", text)
    product_match = re.search(
        r"\b(?:product|producto)\s+(?!type\b|tipo\b|last\b|this\b|by\b|por\b)([a-z0-9_]+)\b",
        text,
    )
    quoted_step = re.search(r"[\"']([^\"']{3,120})[\"']", question)
    reference_now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    start, end = _period(text, reference_now)
    comparison = (
        "previous_period"
        if any(value in text for value in (
            "compare", "compared", "versus", " vs ", "previous period",
            "compara", "comparado", "periodo anterior",
        ))
        else previous.get("comparison", "none") if re.search(r"\b(it|this|eso|esto)\b", text) else "none"
    )
    if comparison == "previous_period" and any(value in text for value in ("previous month", "last month", "mes anterior", "mes pasado")):
        start = reference_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        end = reference_now
    plan = AnalyticalQueryPlan(
        metric=metric,
        group_by=group_by,
        start=start or previous.get("start"),
        end=end or previous.get("end"),
        comparison=comparison,
        line_ref=(f"line_{line_match.group(1)}" if line_match else previous.get("line_ref")),
        station_ref=(f"station_{station_match.group(1)}" if station_match else previous.get("station_ref")),
        product_ref=product_match.group(1) if product_match else previous.get("product_ref"),
        step_name=quoted_step.group(1) if quoted_step else previous.get("step_name"),
        shift_number=(
            int(shift_match.group(1)) if shift_match
            else 3 if any(value in text for value in ("night shift", "turno de noche", "turno nocturno"))
            else previous.get("shift_number")
        ),
        min_samples=int(previous.get("min_samples", 20)),
        limit=int(previous.get("limit", 10)),
    )
    tool = METRIC_TO_TOOL[metric]
    if plan.line_ref and tool not in {"shift_performance", "downtime_proxy"}:
        return AnalyticalResolution(
            clarification_needed=True,
            clarification_question=(
                "This dataset does not reliably link step-level metrics to a production line. "
                "Choose a station, operation, or remove the line filter."
            ),
        )
    if plan.shift_number and tool not in {"shift_performance", "downtime_proxy"}:
        return AnalyticalResolution(
            clarification_needed=True,
            clarification_question=(
                "This dataset does not reliably link step-level metrics to a shift. "
                "Choose a station, operation, or remove the shift filter."
            ),
        )
    if plan.product_ref and tool in {"shift_performance", "downtime_proxy"}:
        return AnalyticalResolution(
            clarification_needed=True,
            clarification_question=(
                "Product filters are not available for shift-output records. "
                "Choose losses, failures, rework, cycle time, or remove the product filter."
            ),
        )
    return AnalyticalResolution(plan=plan)


def _resolve_entity(db: Database, collection: str, reference: str | None) -> ObjectId | None:
    if not reference:
        return None
    if ObjectId.is_valid(reference):
        return ObjectId(reference)
    normalized = _plain(reference).replace(" ", "_")
    candidates = list(db[collection].find({}, {"name": 1, "title": 1, "code": 1, "number": 1}).limit(500))
    scored = []
    for item in candidates:
        values = [str(item.get(key)) for key in ("name", "title", "code", "number") if item.get(key) is not None]
        score = max((SequenceMatcher(None, normalized, _plain(value).replace(" ", "_")).ratio() for value in values), default=0)
        if normalized in {_plain(value).replace(" ", "_") for value in values}:
            score = 1
        scored.append((score, item["_id"]))
    scored.sort(key=lambda item: item[0], reverse=True)
    if not scored or scored[0][0] < .78 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        raise ValueError(f"unknown or ambiguous {collection[:-1]}: {reference}")
    return scored[0][1]


def _resolve_distinct_value(
    db: Database,
    collection: str,
    field: str,
    reference: str | None,
    label: str,
) -> str | None:
    if not reference:
        return None
    normalized = _plain(reference).replace(" ", "_")
    values = [value for value in db[collection].distinct(field) if isinstance(value, str) and value]
    if reference in values:
        return reference
    normalized_matches = [
        value for value in values if _plain(value).replace(" ", "_") == normalized
    ]
    if len(normalized_matches) == 1:
        return normalized_matches[0]
    scored = sorted(
        (
            max(
                SequenceMatcher(None, normalized, _plain(value).replace(" ", "_")).ratio(),
                1.0 if normalized == _plain(value).replace(" ", "_") else 0.0,
            ),
            value,
        )
        for value in values
    )
    scored.reverse()
    if not scored or scored[0][0] < .78 or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        raise ValueError(f"unknown or ambiguous {label}: {reference}")
    return scored[0][1]


def _comparison_rows(metric: str, current: list[dict[str, Any]], previous: list[dict[str, Any]]) -> list[dict[str, Any]]:
    value_field = {
        "production_loss": "lossCount",
        "step_failures": "failedSteps",
        "rework_rate": "reworkRate",
        "cycle_time": "p95Sec",
        "shift_fulfillment": "creatingFulfillment",
        "operator_support": "retryDelta",
        "first_pass_yield": "firstPassYield",
        "production_output": "completedProducts",
        "downtime_proxy": "downtimeProxyMinutes",
    }[metric]

    def jsonable(value: Any) -> Any:
        if isinstance(value, ObjectId):
            return str(value)
        if isinstance(value, dict):
            return {key: jsonable(item) for key, item in value.items()}
        return value

    def identity(row: dict[str, Any]) -> Any:
        if metric == "shift_fulfillment":
            return {"lineId": jsonable(row.get("lineId")), "shiftNumber": row.get("shiftNumber")}
        return jsonable(row.get("key") or {
            key: row.get(key) for key in ("operatorId", "stationId", "stepName", "shiftNumber")
            if row.get(key) is not None
        })

    def summarized(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = identity(row)
            token = json.dumps(key, sort_keys=True, default=str)
            item = grouped.setdefault(token, {"key": key, "values": [], "samples": 0})
            value = row.get(value_field)
            if isinstance(value, (int, float)):
                item["values"].append(float(value))
            item["samples"] += int(row.get("samples") or row.get("steps") or 1)
        return grouped

    current_groups = summarized(current)
    previous_groups = summarized(previous)
    output = []
    for token in sorted(set(current_groups) | set(previous_groups)):
        current_item = current_groups.get(token)
        previous_item = previous_groups.get(token)
        if current_item is None:
            current_item = {"key": previous_item["key"], "values": [], "samples": 0}
        if previous_item is None:
            previous_item = {"key": current_item["key"], "values": [], "samples": 0}
        current_value = sum(current_item["values"]) / len(current_item["values"]) if current_item["values"] else None
        previous_value = sum(previous_item["values"]) / len(previous_item["values"]) if previous_item["values"] else None
        absolute = current_value - previous_value if current_value is not None and previous_value is not None else None
        relative = absolute / previous_value if absolute is not None and previous_value not in (None, 0) else None
        output.append({
            "key": current_item["key"],
            "metric": value_field,
            "currentValue": current_value,
            "previousValue": previous_value,
            "absoluteChange": absolute,
            "relativeChange": relative,
            "currentSamples": current_item["samples"],
            "previousSamples": previous_item["samples"],
        })
    output.sort(key=lambda row: abs(row["relativeChange"] or 0), reverse=True)
    return output


def execute_analytical_plan(db: Database, raw: dict[str, Any]) -> dict[str, Any]:
    """Execute a validated plan exclusively through approved analytics tools."""
    from .analytics import run_tool

    plan = AnalyticalQueryPlan.model_validate(raw)
    tool = METRIC_TO_TOOL[plan.metric]
    if plan.line_ref and tool not in {"shift_performance", "downtime_proxy"}:
        raise ValueError("line filters are currently available only for shift performance and downtime proxy")
    if plan.station_ref and tool in {"production_loss_ranking", "shift_performance"}:
        raise ValueError("station filters are not available for the selected metric")
    if plan.shift_number and tool not in {"shift_performance", "downtime_proxy"}:
        raise ValueError("shift filters are currently available only for shift performance and downtime proxy")
    if plan.product_ref and tool in {"shift_performance", "downtime_proxy"}:
        raise ValueError("product filters are not available for shift performance or downtime proxy")
    parameters: dict[str, Any] = {"limit": plan.limit}
    if plan.start:
        parameters["start"] = plan.start
    if plan.end:
        parameters["end"] = plan.end
    if tool == "production_loss_ranking":
        parameters["dimension"] = plan.group_by
    elif tool in {"step_failure_ranking", "step_rework_rate", "cycle_time_anomalies", "first_pass_yield"}:
        parameters["dimension"] = plan.group_by
        station_id = _resolve_entity(db, "stations", plan.station_ref)
        if station_id:
            parameters["station_id"] = station_id
        step_name = _resolve_distinct_value(
            db, "products.steps", "persistedStepDefinition.name", plan.step_name, "operation"
        )
        if step_name:
            parameters["step_name"] = step_name
        product_type = _resolve_distinct_value(db, "products", "abas", plan.product_ref, "product")
        if product_type:
            parameters["product_type"] = product_type
        if tool in {"step_rework_rate", "cycle_time_anomalies", "first_pass_yield"}:
            parameters["min_samples"] = plan.min_samples
    elif tool == "shift_performance":
        line_id = _resolve_entity(db, "lines", plan.line_ref)
        if line_id:
            parameters["line_id"] = line_id
        if plan.shift_number:
            parameters["shift_number"] = plan.shift_number
    elif tool == "downtime_proxy":
        parameters["dimension"] = plan.group_by
        line_id = _resolve_entity(db, "lines", plan.line_ref)
        if line_id:
            parameters["line_id"] = line_id
        if plan.shift_number:
            parameters["shift_number"] = plan.shift_number
    elif tool == "production_output":
        parameters["dimension"] = plan.group_by
        product_type = _resolve_distinct_value(db, "products", "abas", plan.product_ref, "product")
        if product_type:
            parameters["product_type"] = product_type
    elif tool == "operator_context_performance":
        station_id = _resolve_entity(db, "stations", plan.station_ref)
        if station_id:
            parameters["station_id"] = station_id
        step_name = _resolve_distinct_value(db, "operator_events", "stepName", plan.step_name, "operation")
        if step_name:
            parameters["step_name"] = step_name
        product_type = _resolve_distinct_value(db, "operator_events", "productType", plan.product_ref, "product")
        if product_type:
            parameters["product_type"] = product_type
    if tool == "production_loss_ranking":
        product_type = _resolve_distinct_value(db, "products", "abas", plan.product_ref, "product")
        if product_type:
            parameters["product_type"] = product_type

    current = run_tool(db, tool, parameters)
    rows = list(current.rows)
    evidence: dict[str, Any] = {
        "readOnly": True,
        "delegatedTools": [tool],
        "current": current.evidence,
        "contractVersion": CONTRACT_VERSION,
    }
    warnings = list(current.warnings)
    if plan.comparison == "previous_period":
        if not plan.start or not plan.end:
            raise ValueError("comparison requires an explicit or relative time period")
        duration = plan.end - plan.start
        previous_parameters = {
            **parameters,
            "start": plan.start - duration,
            "end": plan.start,
        }
        previous = run_tool(db, tool, previous_parameters)
        rows = _comparison_rows(plan.metric, current.rows, previous.rows)[:plan.limit]
        evidence["previous"] = previous.evidence
        evidence["comparisonMethod"] = "matched approved-tool result groups"
        warnings.extend(previous.warnings)
    return {
        "plan": plan.model_dump(),
        "delegatedTool": tool,
        "rows": rows,
        "evidence": evidence,
        "warnings": sorted(set(warnings + [
            "Comparisons describe observed differences and do not prove causality."
        ])),
    }
