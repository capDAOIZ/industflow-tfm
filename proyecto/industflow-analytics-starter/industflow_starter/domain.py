"""Executable semantic contract for the Industflow analytics slice."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


MAX_OPERATIONAL_CYCLE_SECONDS = 8 * 60 * 60

# Conservative filters used by canonical KPI queries.
COMPLETED_PRODUCT_FILTER: dict[str, Any] = {
    "deleted": False,
    "done": True,
}
SCRAP_PRODUCT_FILTER: dict[str, Any] = {
    **COMPLETED_PRODUCT_FILTER,
    "status": False,
}
OBSERVED_SHIFT_FILTER: dict[str, Any] = {
    "deleted": False,
    "$or": [
        {"created": {"$gt": 0}},
        {"finished": {"$gt": 0}},
        {"downtimes.0": {"$exists": True}},
    ],
}
ELIGIBLE_FIRST_ATTEMPT_FILTER: dict[str, Any] = {
    "deleted": False,
    "stepData.0": {"$exists": True},
    "stepData.0.skipped": {"$ne": True},
    "stepData.0.status": {"$type": "bool"},
}
VALID_OPERATIONAL_CYCLE_FILTER: dict[str, Any] = {
    "deleted": False,
    "lastData.startAt": {"$exists": True},
    "lastData.endAt": {"$exists": True},
    "$expr": {
        "$and": [
            {"$gte": ["$lastData.endAt", "$lastData.startAt"]},
            {
                "$lte": [
                    {"$subtract": ["$lastData.endAt", "$lastData.startAt"]},
                    MAX_OPERATIONAL_CYCLE_SECONDS * 1000,
                ]
            },
        ]
    },
}


@dataclass(frozen=True)
class EntityDefinition:
    name: str
    collection: str
    grain: str
    primary_time: str
    notes: str


@dataclass(frozen=True)
class KPIDefinition:
    name: str
    description: str
    numerator: str
    denominator: str
    unit: str
    eligibility: str
    limitations: str


ENTITIES = [
    EntityDefinition(
        "product",
        "products",
        "one serialized produced piece",
        "createdAt",
        "done=true means production is complete; status=false means NOK",
    ),
    EntityDefinition(
        "step",
        "products.steps",
        "one configured step instance on one product",
        "createdAt",
        "stepData[] is attempt history; lastData is the latest snapshot",
    ),
    EntityDefinition(
        "workshift",
        "workshifts",
        "one line x shift date x shift number",
        "startedAt",
        "scheduled-only shifts cannot be distinguished from true zero-output shifts",
    ),
    EntityDefinition(
        "line",
        "lines",
        "one production line definition",
        "createdAt",
        "configuration collection; full-history scan",
    ),
    EntityDefinition(
        "station",
        "stations",
        "one production terminal or station",
        "createdAt",
        "station names and identities are aliased",
    ),
    EntityDefinition(
        "defect_code",
        "defectcode",
        "one controlled defect-code entry",
        "createdAt",
        "product codes use entityType='product' in the supplied bundle",
    ),
]

KPIS = [
    KPIDefinition(
        "scrap_rate",
        "Share of completed products whose final product status is NOK.",
        "completed products with status=false",
        "all completed products",
        "ratio",
        "products where deleted=false and done=true",
        "A NOK product may not have a defect code; status is authoritative for scrap.",
    ),
    KPIDefinition(
        "first_pass_yield",
        "Share of recorded, non-skipped first step attempts that passed.",
        "eligible first attempts with status=true",
        "all eligible first attempts",
        "ratio",
        "stepData[0] exists, skipped!=true, status is boolean",
        "Computed per step instance; it is not whole-product rolled throughput yield.",
    ),
    KPIDefinition(
        "rework_rate",
        "Share of step instances with more than one recorded attempt.",
        "steps where size(stepData)>1",
        "steps with at least one attempt",
        "ratio",
        "deleted=false and stepData[0] exists",
        "A retry indicates repeated execution, not necessarily a formal rework order.",
    ),
    KPIDefinition(
        "creating_fulfillment",
        "Created output relative to expected creating output for an observed shift.",
        "workshift.created",
        "workshift.expectedCreatingOutput",
        "ratio",
        "observed shift and expectedCreatingOutput>0",
        "Scheduled-only zero-activity shifts are excluded until completion is confirmed.",
    ),
    KPIDefinition(
        "packing_fulfillment",
        "Finished output relative to expected packing output for an observed shift.",
        "workshift.finished",
        "workshift.expectedPackingOutput",
        "ratio",
        "observed shift and expectedPackingOutput>0",
        "Created and finished pieces can belong to different production flow stages.",
    ),
    KPIDefinition(
        "downtime_minutes",
        "Duration of valid, non-cancelled downtime entries.",
        "sum of positive downtime durations",
        "not applicable",
        "minutes",
        "cancelled!=true and computed duration is within (0, shiftTime]",
        "Downtime times are represented as hour/minute fields, not timestamps.",
    ),
    KPIDefinition(
        "operational_cycle_time",
        "Latest step-attempt duration suitable for operational distributions.",
        "lastData.endAt - lastData.startAt",
        "not applicable",
        "seconds",
        f"duration is non-negative and <= {MAX_OPERATIONAL_CYCLE_SECONDS} seconds",
        "Longer values remain available as quality exceptions but are excluded from KPI baselines.",
    ),
]


def semantic_catalog() -> dict[str, Any]:
    return {
        "entities": [asdict(entity) for entity in ENTITIES],
        "kpis": [asdict(kpi) for kpi in KPIS],
        "rules": {
            "completed_product_filter": COMPLETED_PRODUCT_FILTER,
            "scrap_product_filter": SCRAP_PRODUCT_FILTER,
            "observed_shift_filter": OBSERVED_SHIFT_FILTER,
            "eligible_first_attempt_filter": ELIGIBLE_FIRST_ATTEMPT_FILTER,
            "valid_operational_cycle_filter": VALID_OPERATIONAL_CYCLE_FILTER,
        },
    }
