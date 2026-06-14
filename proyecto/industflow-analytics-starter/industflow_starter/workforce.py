"""Privacy-preserving synthetic workforce context for demo databases."""
from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import DBRef, ObjectId
from pymongo import ASCENDING, DESCENDING
from pymongo.database import Database


PROFILES_COLLECTION = "workforce_profiles"
EVENTS_COLLECTION = "operator_events"
INTERVENTIONS_COLLECTION = "operator_interventions"
PROFILE_VERSION = "workforce_profile_v1"
EVENT_VERSION = "operator_context_event_v1"
INTERVENTION_VERSION = "operator_intervention_v1"
WORKFORCE_SCENARIOS = {
    "workforce_normal",
    "operator_learning_curve",
    "station_context_issue",
    "training_improvement",
    "workforce_mixed",
}
NON_CAUSALITY_WARNING = (
    "Workforce context signals identify conditions worth investigating; "
    "they do not measure individual capability or prove causality."
)


def ensure_demo_database(db: Database) -> None:
    if not db.name.startswith("mip_demo"):
        raise ValueError("workforce context is allowed only in mip_demo* databases")


def ensure_indexes(db: Database) -> None:
    ensure_demo_database(db)
    db[PROFILES_COLLECTION].create_index([("team", ASCENDING)])
    db[EVENTS_COLLECTION].create_index([("operatorId", ASCENDING), ("startedAt", DESCENDING)])
    db[EVENTS_COLLECTION].create_index([("stationId", ASCENDING), ("stepName", ASCENDING)])
    db[EVENTS_COLLECTION].create_index([("shiftNumber", ASCENDING), ("startedAt", DESCENDING)])
    db[INTERVENTIONS_COLLECTION].create_index([("operatorId", ASCENDING), ("occurredAt", DESCENDING)])


def validate_synthetic(document: dict[str, Any], contract: str) -> dict[str, Any]:
    if document.get("synthetic") is not True:
        raise ValueError("workforce context documents must declare synthetic=true")
    if document.get("contractVersion") != contract:
        raise ValueError(f"contractVersion must be {contract}")
    forbidden = {
        "name", "email", "username", "employeeid", "createdby", "userid",
        "firstname", "lastname", "phone", "address",
    }

    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return {
                str(key).lower()
                for key in value
            }.union(*(keys(item) for item in value.values()))
        if isinstance(value, list):
            return set().union(*(keys(item) for item in value))
        return set()

    found = forbidden.intersection(keys(document))
    if found:
        raise ValueError(f"personal identifiers are forbidden: {sorted(found)}")
    return document


def _operator_id(station_id: ObjectId, slot: int) -> str:
    digest = hashlib.sha256(f"{station_id}|{slot}".encode()).hexdigest()[:6]
    return f"anonymous_operator_{digest}"


def _line_id(db: Database, station_id: ObjectId) -> ObjectId | None:
    station = db["stations"].find_one({"_id": station_id}, {"line": 1})
    line = (station or {}).get("line")
    if isinstance(line, DBRef):
        return line.id
    if isinstance(line, ObjectId):
        return line
    return None


def generate_workforce_documents(
    db: Database,
    steps: list[dict[str, Any]],
    products: dict[ObjectId, dict[str, Any]],
    scenario: str,
    seed: str,
    shift_number: int,
) -> list[tuple[str, dict[str, Any]]]:
    """Create stable pseudonymous assignments linked to generated step documents."""
    ensure_indexes(db)
    rng = random.Random(seed)
    documents: list[tuple[str, dict[str, Any]]] = []
    intervention_created: set[str] = set()
    station_ids = sorted({
        str((step.get("lastData") or {}).get("createdFrom"))
        for step in steps
        if isinstance((step.get("lastData") or {}).get("createdFrom"), ObjectId)
    })
    affected_station = ObjectId(station_ids[0]) if station_ids else None
    context_counts: dict[tuple[ObjectId, str, Any], int] = {}
    slots: dict[ObjectId, int] = {}
    for step in steps:
        latest = step.get("lastData") or {}
        station_id = latest.get("createdFrom")
        product = products.get(step.get("productId"), {})
        if not isinstance(station_id, ObjectId):
            continue
        context = (
            station_id,
            step.get("persistedStepDefinition", {}).get("name", "unknown"),
            product.get("abas"),
        )
        occurrence = context_counts.get(context, 0)
        slots[step["_id"]] = occurrence % 3
        context_counts[context] = occurrence + 1
    target_times: dict[tuple[str, str, ObjectId], list[datetime]] = {}
    if scenario in {"training_improvement", "workforce_mixed"}:
        for step in steps:
            latest = step.get("lastData") or {}
            station_id = latest.get("createdFrom")
            started = latest.get("startAt")
            if not isinstance(station_id, ObjectId) or not isinstance(started, datetime):
                continue
            if slots.get(step["_id"]) != 0:
                continue
            operator_id = _operator_id(station_id, 0)
            key = (
                operator_id,
                step.get("persistedStepDefinition", {}).get("name", "unknown"),
                station_id,
            )
            target_times.setdefault(key, []).append(started)
    for step in steps:
        latest = step.get("lastData") or {}
        station_id = latest.get("createdFrom")
        if not isinstance(station_id, ObjectId):
            continue
        slot = slots.get(step["_id"], 0)
        operator_id = _operator_id(station_id, slot)
        line_id = _line_id(db, station_id)
        profile = validate_synthetic({
            "_id": operator_id,
            "contractVersion": PROFILE_VERSION,
            "synthetic": True,
            "team": f"team_{shift_number}",
            "allowedLines": [line_id] if line_id else [],
            "allowedStations": [station_id],
            "shiftNumbers": [shift_number],
            "activeFrom": latest.get("startAt"),
            "activeTo": None,
        }, PROFILE_VERSION)
        documents.append((PROFILES_COLLECTION, profile))
        product_id = step.get("productId")
        product = products.get(product_id, {})
        started = latest.get("startAt")
        ended = latest.get("endAt")
        duration = max(0.0, (ended - started).total_seconds()) if started and ended else 0.0
        attempts = len(step.get("stepData") or [latest])
        status = bool(step.get("status", latest.get("status", True)))
        target_operator = slot == 0
        context_key = (
            operator_id,
            step.get("persistedStepDefinition", {}).get("name", "unknown"),
            station_id,
        )
        context_times = sorted(target_times.get(context_key, []))
        intervention_at = (
            context_times[len(context_times) // 2] if context_times else None
        )
        before_intervention = bool(
            intervention_at and started and started < intervention_at
        )
        after_intervention = bool(
            intervention_at and started and started >= intervention_at
        )
        if (
            scenario in {"operator_learning_curve", "workforce_mixed"}
            and target_operator
            and not after_intervention
        ):
            duration *= 1.55
            attempts = max(attempts, 2 if rng.random() < .65 else 1)
            status = status and rng.random() > .2
        if (
            scenario in {"station_context_issue", "workforce_mixed"}
            and station_id == affected_station
        ):
            duration *= 1.4
            attempts = max(attempts, 2 if rng.random() < .5 else 1)
        if scenario in {"training_improvement", "workforce_mixed"} and target_operator:
            if before_intervention:
                duration *= 1.55
                attempts = 2
            elif after_intervention:
                duration *= .8
                attempts = 1
                status = True
            if operator_id not in intervention_created:
                intervention_created.add(operator_id)
                intervention = validate_synthetic({
                    "_id": hashlib.sha256(f"{seed}|{operator_id}|training".encode()).hexdigest()[:24],
                    "contractVersion": INTERVENTION_VERSION,
                    "synthetic": True,
                    "operatorId": operator_id,
                    "interventionType": "targeted_training",
                    "stepName": step.get("persistedStepDefinition", {}).get("name"),
                    "stationId": station_id,
                    "occurredAt": intervention_at or started,
                    "evaluationWindowDays": 14,
                }, INTERVENTION_VERSION)
                documents.append((INTERVENTIONS_COLLECTION, intervention))
        event = validate_synthetic({
            "_id": hashlib.sha256(f"{seed}|{step['_id']}|{operator_id}".encode()).hexdigest()[:24],
            "contractVersion": EVENT_VERSION,
            "synthetic": True,
            "operatorId": operator_id,
            "productId": product_id,
            "stepId": step["_id"],
            "stepName": step.get("persistedStepDefinition", {}).get("name", "unknown"),
            "productType": product.get("abas"),
            "stationId": station_id,
            "lineId": line_id,
            "shiftNumber": shift_number,
            "startedAt": started,
            "endedAt": started + timedelta(seconds=duration) if started else ended,
            "status": status,
            "attempts": attempts,
            "scenario": scenario,
        }, EVENT_VERSION)
        documents.append((EVENTS_COLLECTION, event))
    return documents


def workforce_summary(db: Database) -> dict[str, Any]:
    available = EVENTS_COLLECTION in db.list_collection_names()
    return {
        "contractVersion": "workforce_summary_v1",
        "available": available,
        "syntheticOnly": True,
        "profiles": db[PROFILES_COLLECTION].count_documents({}) if available else 0,
        "events": db[EVENTS_COLLECTION].count_documents({}) if available else 0,
        "interventions": db[INTERVENTIONS_COLLECTION].count_documents({}) if available else 0,
        "warning": NON_CAUSALITY_WARNING,
    }
