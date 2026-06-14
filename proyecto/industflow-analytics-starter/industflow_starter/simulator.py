"""Deterministic synthetic production simulator based on historical documents."""
from __future__ import annotations

import random
import time
import hashlib
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import DBRef, ObjectId
from pymongo import DESCENDING
from pymongo.database import Database

from .db import COLLECTIONS
from .streaming import CHECKPOINTS_COLLECTION, IncrementalIngestor
from .workforce import (
    EVENTS_COLLECTION as WORKFORCE_EVENTS_COLLECTION,
    INTERVENTIONS_COLLECTION,
    PROFILES_COLLECTION,
    WORKFORCE_SCENARIOS,
    ensure_indexes as ensure_workforce_indexes,
    generate_workforce_documents,
    workforce_summary,
)


DEMO_STATE_COLLECTION = "_mip_demo_state"
DEMO_RUNS_COLLECTION = "_mip_demo_runs"
PROFILE_ID = "historical_profile_v1"
SCENARIOS = {
    "normal",
    "defect_spike",
    "station_slowdown",
    "shift_underperformance",
    "mixed",
    *WORKFORCE_SCENARIOS,
}
DOMAIN_COLLECTIONS = [name.removeprefix("platform.") for name in COLLECTIONS]


@dataclass(frozen=True)
class SimulationResult:
    status: str
    scenario: str
    seed: int
    cycles: int
    generated_products: int
    generated_steps: int
    generated_shifts: int
    stream_runs: list[dict[str, Any]]
    target_station_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _safe_ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _replace_references(value: Any, mapping: dict[ObjectId, ObjectId]) -> Any:
    if isinstance(value, ObjectId):
        return mapping.get(value, value)
    if isinstance(value, DBRef):
        return DBRef(value.collection, mapping.get(value.id, value.id), value.database)
    if isinstance(value, list):
        return [_replace_references(item, mapping) for item in value]
    if isinstance(value, dict):
        return {key: _replace_references(item, mapping) for key, item in value.items()}
    return value


def _set_common_times(document: dict[str, Any], timestamp: datetime) -> None:
    document["createdAt"] = timestamp
    document["modifiedAt"] = timestamp
    if "startAt" in document:
        document["startAt"] = timestamp


class DemoEnvironment:
    """Manage an isolated demo database derived from the immutable sample."""

    def __init__(self, source_db: Database, demo_name: str = "mip_demo"):
        if demo_name == source_db.name:
            raise ValueError("demo database must be different from the source database")
        if not demo_name.startswith("mip_demo"):
            raise ValueError("demo database name must start with 'mip_demo'")
        self.source_db = source_db
        self.demo_db = source_db.client[demo_name]

    def initialize(self) -> dict[str, Any]:
        self.source_db.client.drop_database(self.demo_db.name)
        for name in DOMAIN_COLLECTIONS:
            self.source_db[name].aggregate([{"$match": {}}, {"$out": {
                "db": self.demo_db.name,
                "coll": name,
            }}])
            self._copy_indexes(name)
        profile = self.build_profile()
        self.demo_db[DEMO_STATE_COLLECTION].replace_one(
            {"_id": PROFILE_ID},
            {"_id": PROFILE_ID, **profile, "initializedAt": _utc_now()},
            upsert=True,
        )
        self.demo_db[DEMO_RUNS_COLLECTION].create_index([("startedAt", DESCENDING)])
        ensure_workforce_indexes(self.demo_db)
        return self.status()

    def _copy_indexes(self, collection: str) -> None:
        for name, definition in self.source_db[collection].index_information().items():
            if name == "_id_":
                continue
            options = {
                key: value for key, value in definition.items()
                if key not in {"v", "key", "ns"}
            }
            self.demo_db[collection].create_index(definition["key"], **options)

    def build_profile(self) -> dict[str, Any]:
        products = self.source_db["products"]
        steps = self.source_db["products.steps"]
        shifts = self.source_db["workshifts"]
        completed = products.count_documents({"deleted": False, "done": True})
        scrap = products.count_documents({"deleted": False, "done": True, "status": False})
        eligible_steps = steps.count_documents({"deleted": False, "stepData.0": {"$exists": True}})
        failed_steps = steps.count_documents({"deleted": False, "done": True, "status": False})
        retried_steps = steps.count_documents({"deleted": False, "stepData.1": {"$exists": True}})
        cycle_rows = list(steps.aggregate([
            {"$match": {
                "deleted": False,
                "lastData.startAt": {"$type": "date"},
                "lastData.endAt": {"$type": "date"},
            }},
            {"$project": {"seconds": {"$divide": [
                {"$subtract": ["$lastData.endAt", "$lastData.startAt"]}, 1000
            ]}}},
            {"$match": {"seconds": {"$gte": 0, "$lte": 28800}}},
            {"$group": {
                "_id": None,
                "median": {"$median": {"input": "$seconds", "method": "approximate"}},
                "p90": {"$percentile": {
                    "input": "$seconds", "p": [0.9], "method": "approximate"
                }},
            }},
        ]))
        cycle = cycle_rows[0] if cycle_rows else {"median": 30.0, "p90": [120.0]}
        product_templates = [
            row["_id"] for row in products.find(
                {"deleted": False, "done": True, "steps.0": {"$exists": True}},
                {"_id": 1},
            ).sort("_id", DESCENDING).limit(100)
        ]
        shift_templates = [
            row["_id"] for row in shifts.find(
                {
                    "deleted": False,
                    "expectedCreatingOutput": {"$gt": 0},
                    "expectedPackingOutput": {"$gt": 0},
                },
                {"_id": 1},
            ).sort("_id", DESCENDING).limit(50)
        ]
        defect_codes = self.source_db["defectcode"].distinct(
            "code", {"deleted": False, "entityType": {"$in": ["product", "PRODUCT"]}}
        )
        station_ids = self.source_db["stations"].distinct("_id", {"deleted": False})
        if not product_templates:
            raise RuntimeError("source database has no eligible product templates")
        if not shift_templates:
            raise RuntimeError("source database has no eligible workshift templates")
        if not defect_codes:
            raise RuntimeError("source database has no active product defect codes")
        if not station_ids:
            raise RuntimeError("source database has no active stations")
        return {
            "profileVersion": PROFILE_ID,
            "sourceDatabase": self.source_db.name,
            "sourceCounts": {
                name: self.source_db[name].count_documents({}) for name in DOMAIN_COLLECTIONS
            },
            "scrapRate": _safe_ratio(scrap, completed),
            "stepFailureRate": _safe_ratio(failed_steps, eligible_steps),
            "retryRate": _safe_ratio(retried_steps, eligible_steps),
            "cycleMedianSeconds": max(float(cycle["median"]), 1.0),
            "cycleP90Seconds": max(float(cycle["p90"][0]), 1.0),
            "productTemplateIds": product_templates,
            "shiftTemplateIds": shift_templates,
            "defectCodes": defect_codes,
            "stationIds": station_ids,
        }

    def profile(self) -> dict[str, Any]:
        profile = self.demo_db[DEMO_STATE_COLLECTION].find_one({"_id": PROFILE_ID})
        if not profile:
            raise RuntimeError("demo database is not initialized; run `mip demo init`")
        return profile

    def status(self) -> dict[str, Any]:
        profile = self.demo_db[DEMO_STATE_COLLECTION].find_one(
            {"_id": PROFILE_ID},
            {"productTemplateIds": 0, "shiftTemplateIds": 0, "stationIds": 0},
        )
        return {
            "sourceDatabase": self.source_db.name,
            "demoDatabase": self.demo_db.name,
            "initialized": bool(profile),
            "profile": profile,
            "counts": {
                name: self.demo_db[name].count_documents({}) for name in DOMAIN_COLLECTIONS
            },
            "simulationRuns": self.demo_db[DEMO_RUNS_COLLECTION].count_documents({}),
            "workforce": workforce_summary(self.demo_db),
            "stream": IncrementalIngestor(self.demo_db).status(),
        }


class ProductionSimulator:
    """Generate coherent synthetic documents and submit them as incremental events."""

    def __init__(self, environment: DemoEnvironment, seed: int = 42):
        self.environment = environment
        self.source_db = environment.source_db
        self.db = environment.demo_db
        self.profile = environment.profile()
        self.station_ids = set(self.profile["stationIds"])
        self.seed = seed
        self.random = random.Random(seed)
        self.ingestor = IncrementalIngestor(self.db)
        self.target_station_id: ObjectId | None = None

    def _new_object_id(self) -> ObjectId:
        return ObjectId(self.random.getrandbits(96).to_bytes(12, "big"))

    def _run_signature(
        self,
        scenario: str,
        cycles: int,
        products_per_cycle: int,
        started_at: datetime,
        trigger_observer: bool,
    ) -> str:
        return (
            f"{self.seed}|{scenario}|{cycles}|{products_per_cycle}|"
            f"{started_at.isoformat()}|observer={trigger_observer}"
        )

    def run(
        self,
        scenario: str = "normal",
        cycles: int = 1,
        products_per_cycle: int = 5,
        interval_seconds: float = 0,
        trigger_observer: bool = True,
        start_at: datetime | None = None,
    ) -> SimulationResult:
        if scenario not in SCENARIOS:
            raise ValueError(f"scenario must be one of {sorted(SCENARIOS)}")
        if cycles < 1 or products_per_cycle < 1 or interval_seconds < 0:
            raise ValueError("cycles and products_per_cycle must be positive")
        started_at = start_at or _utc_now()
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        else:
            started_at = started_at.astimezone(timezone.utc)
        signature = self._run_signature(
            scenario, cycles, products_per_cycle, started_at, trigger_observer
        )
        run_id = ObjectId(hashlib.sha256(signature.encode("utf-8")).digest()[:12])
        existing = self.db[DEMO_RUNS_COLLECTION].find_one({
            "_id": run_id,
            "status": {"$in": ["completed", "completed_with_errors"]},
        })
        if existing:
            return SimulationResult(**existing["result"])
        concurrent = self.db[DEMO_RUNS_COLLECTION].find_one({
            "_id": {"$ne": run_id},
            "status": "running",
        })
        if concurrent:
            raise RuntimeError(
                "another demo simulation is already running; scenarios must run sequentially"
            )
        self.random = random.Random(signature)
        self.target_station_id = None
        self.db[DEMO_RUNS_COLLECTION].replace_one({"_id": run_id}, {
            "_id": run_id,
            "status": "running",
            "scenario": scenario,
            "seed": self.seed,
            "startedAt": started_at,
        }, upsert=True)
        stream_runs: list[dict[str, Any]] = []
        total_products = total_steps = total_shifts = 0
        try:
            for cycle in range(cycles):
                clock = started_at + timedelta(minutes=cycle)
                events, counts = self.generate_cycle(
                    scenario, products_per_cycle, clock
                )
                stream_result = self.ingestor.process(
                    events, trigger_observer=trigger_observer
                )
                stream_runs.append(stream_result.to_dict())
                total_products += counts["products"]
                total_steps += counts["steps"]
                total_shifts += counts["shifts"]
                if interval_seconds and cycle + 1 < cycles:
                    time.sleep(interval_seconds)
        except Exception as exc:
            self.db[DEMO_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
                "status": "failed",
                "completedAt": _utc_now(),
                "error": str(exc),
            }})
            raise
        status = (
            "completed"
            if all(run["status"] == "completed" for run in stream_runs)
            else "completed_with_errors"
        )
        result = SimulationResult(
            status=status,
            scenario=scenario,
            seed=self.seed,
            cycles=cycles,
            generated_products=total_products,
            generated_steps=total_steps,
            generated_shifts=total_shifts,
            stream_runs=stream_runs,
            target_station_id=(
                str(self.target_station_id) if self.target_station_id else None
            ),
        )
        self.db[DEMO_RUNS_COLLECTION].update_one({"_id": run_id}, {"$set": {
            "status": status,
            "completedAt": _utc_now(),
            "result": result.to_dict(),
        }})
        return result

    def generate_cycle(
        self, scenario: str, products_per_cycle: int, clock: datetime
    ) -> tuple[list[dict[str, Any]], dict[str, int]]:
        documents: list[tuple[str, dict[str, Any]]] = []
        product_ids: list[ObjectId] = []
        step_count = 0
        for index in range(products_per_cycle):
            product, steps = self._generate_product(
                scenario, clock + timedelta(seconds=index * 5)
            )
            product_ids.append(product["_id"])
            documents.extend(("products.steps", step) for step in steps)
            documents.append(("products", product))
            step_count += len(steps)
        shift = self._generate_shift(scenario, clock, product_ids)
        documents.append(("workshifts", shift))
        if scenario in WORKFORCE_SCENARIOS:
            products = {
                document["_id"]: document
                for collection, document in documents if collection == "products"
            }
            steps = [
                document for collection, document in documents
                if collection == "products.steps"
            ]
            documents.extend(generate_workforce_documents(
                self.db, steps, products, scenario,
                f"{self.seed}|{scenario}|{clock.isoformat()}",
                int(shift.get("shiftNumber", 1)),
            ))
        events = self._events(documents, clock)
        return events, {
            "products": products_per_cycle,
            "steps": step_count,
            "shifts": 1,
        }

    def _generate_product(
        self, scenario: str, timestamp: datetime
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        template_id = (
            self.profile["productTemplateIds"][0]
            if scenario in WORKFORCE_SCENARIOS
            else self.random.choice(self.profile["productTemplateIds"])
        )
        product = deepcopy(self.source_db["products"].find_one({"_id": template_id}))
        source_steps_by_id = {
            step["_id"]: step for step in self.source_db["products.steps"].find({
            "_id": {"$in": product["steps"]}
        })}
        source_steps = [
            source_steps_by_id[step_id]
            for step_id in product["steps"]
            if step_id in source_steps_by_id
        ]
        if not source_steps:
            raise RuntimeError(f"product template {template_id} has no available steps")
        mapping = {product["_id"]: self._new_object_id()}
        mapping.update({step["_id"]: self._new_object_id() for step in source_steps})
        product = _replace_references(product, mapping)
        product["_id"] = mapping[template_id]
        generated_step_ids = [mapping[step["_id"]] for step in source_steps]
        product["steps"] = generated_step_ids
        for key in ("insertedPieceSteps",):
            product[key] = [
                reference for reference in product.get(key, [])
                if isinstance(reference, DBRef) and reference.id in generated_step_ids
            ]
        for group in product.get("groups", {}).values():
            group["persistedSteps"] = [
                reference for reference in group.get("persistedSteps", [])
                if isinstance(reference, DBRef) and reference.id in generated_step_ids
            ]
        _set_common_times(product, timestamp)
        product["done"] = True
        product["deleted"] = False
        if product.get("createdFrom") not in self.station_ids:
            product["createdFrom"] = self.random.choice(self.profile["stationIds"])
        for group in product.get("groups", {}).values():
            group["done"] = True
            group["inProgress"] = False
            group["modifiedAt"] = timestamp
        failure_rate = float(self.profile["scrapRate"])
        if scenario in {"defect_spike", "mixed"}:
            failure_rate = max(failure_rate, 0.65)
        product["status"] = self.random.random() >= failure_rate
        if product["status"]:
            product.pop("productDefect", None)
        else:
            product["productDefect"] = {
                "defectCode": self.random.choice(self.profile["defectCodes"]),
                "createdAt": timestamp,
                "createdFrom": product.get("createdFrom"),
            }
        generated_steps: list[dict[str, Any]] = []
        for position, source_step in enumerate(source_steps):
            step = _replace_references(deepcopy(source_step), mapping)
            step["_id"] = mapping[source_step["_id"]]
            step["productId"] = product["_id"]
            step_time = timestamp + timedelta(seconds=position * 3)
            self._normalize_step(step, scenario, step_time)
            generated_steps.append(step)
        return product, generated_steps

    def _normalize_step(
        self, step: dict[str, Any], scenario: str, timestamp: datetime
    ) -> None:
        latest = deepcopy(step.get("lastData") or {})
        station_id = latest.get("createdFrom")
        if station_id not in self.station_ids:
            station_id = self.random.choice(self.profile["stationIds"])
        is_slowdown = scenario in {"station_slowdown", "mixed"}
        if is_slowdown and self.target_station_id is None:
            self.target_station_id = station_id
        affected_station = is_slowdown and station_id == self.target_station_id
        median = float(self.profile["cycleMedianSeconds"])
        duration = max(1.0, self.random.lognormvariate(0, 0.35) * median)
        if affected_station:
            duration *= 5
        failure_rate = float(self.profile["stepFailureRate"])
        if affected_station:
            failure_rate = max(failure_rate, 0.45)
        status = self.random.random() >= failure_rate
        end = timestamp + timedelta(seconds=duration)
        _set_common_times(step, end)
        step.update({"done": True, "status": status, "skipped": False, "deleted": False})
        latest.update({
            "createdAt": end,
            "startAt": timestamp,
            "endAt": end,
            "skipped": False,
            "status": status,
            "done": True,
            "createdFrom": station_id,
        })
        step["lastData"] = latest
        step["stepData"] = [deepcopy(latest)]
        retry_rate = float(self.profile["retryRate"])
        if affected_station:
            retry_rate = max(retry_rate, 0.5)
        if self.random.random() < retry_rate:
            retry = deepcopy(latest)
            retry["startAt"] = end + timedelta(seconds=1)
            retry["endAt"] = retry["startAt"] + timedelta(seconds=duration)
            retry["createdAt"] = retry["endAt"]
            step["stepData"].append(retry)
            step["lastData"] = retry
            step["modifiedAt"] = retry["endAt"]

    def _generate_shift(
        self, scenario: str, timestamp: datetime, product_ids: list[ObjectId]
    ) -> dict[str, Any]:
        template_id = self.random.choice(self.profile["shiftTemplateIds"])
        shift = deepcopy(self.source_db["workshifts"].find_one({"_id": template_id}))
        shift["_id"] = self._new_object_id()
        shift["date"] = timestamp.replace(hour=0, minute=0, second=0, microsecond=0)
        shift["startedAt"] = timestamp
        shift["endedAt"] = timestamp + timedelta(minutes=int(shift.get("shiftTime", 480)))
        _set_common_times(shift, timestamp)
        historical_creating_target = int(shift.get("expectedCreatingOutput", 0))
        historical_packing_target = int(shift.get("expectedPackingOutput", 0))
        shift["deleted"] = False
        shift["created"] = len(product_ids)
        shift["finished"] = len(product_ids)
        shift["expectedCreatingOutput"] = len(product_ids)
        shift["expectedPackingOutput"] = len(product_ids)
        shift["createdProducts"] = product_ids
        shift["finishedProducts"] = product_ids
        shift["downtimes"] = []
        if scenario in {"shift_underperformance", "mixed"}:
            shift["expectedCreatingOutput"] = max(
                len(product_ids), historical_creating_target
            )
            shift["expectedPackingOutput"] = max(
                len(product_ids), historical_packing_target
            )
            shift["created"] = max(0, len(product_ids) // 3)
            shift["finished"] = max(0, len(product_ids) // 4)
            shift["createdProducts"] = product_ids[:shift["created"]]
            shift["finishedProducts"] = product_ids[:shift["finished"]]
            shift["downtimes"] = [{
                "reason": "MACHINE_PAUSE",
                "startHour": 0,
                "startMinute": 0,
                "endHour": 2,
                "endMinute": 0,
                "cancelled": False,
            }]
        return shift

    def _events(
        self, documents: list[tuple[str, dict[str, Any]]], timestamp: datetime
    ) -> list[dict[str, Any]]:
        sequences: dict[str, int] = {}
        for collection in {collection for collection, _ in documents}:
            checkpoint = self.db[CHECKPOINTS_COLLECTION].find_one({
                "source": "demo-simulator",
                "partition": collection,
            }) or {}
            sequences[collection] = int(checkpoint.get("sequence", 0))
        events = []
        for collection, document in documents:
            sequences[collection] += 1
            events.append({
                "source": "demo-simulator",
                "partition": collection,
                "sequence": sequences[collection],
                "collection": collection,
                "operation": "upsert",
                "document": document,
                "occurred_at": timestamp,
            })
        return events
