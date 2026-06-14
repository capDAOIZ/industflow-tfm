from datetime import datetime, timedelta, timezone

import pytest
from bson import ObjectId

from industflow_starter.analytics import run_tool
from industflow_starter.db import get_db
from industflow_starter.streaming import IncrementalIngestor
from industflow_starter.workforce import (
    EVENTS_COLLECTION,
    EVENT_VERSION,
    INTERVENTIONS_COLLECTION,
    INTERVENTION_VERSION,
    validate_synthetic,
)


def _event(
    operator: str,
    station: ObjectId,
    index: int,
    *,
    attempts: int = 1,
    status: bool = True,
    started: datetime,
) -> dict:
    return {
        "_id": f"{operator}-{station}-{index}-{started.isoformat()}",
        "contractVersion": EVENT_VERSION,
        "synthetic": True,
        "operatorId": operator,
        "productId": ObjectId(),
        "stepId": ObjectId(),
        "stepName": "precision_assembly",
        "productType": "prod_17",
        "stationId": station,
        "lineId": ObjectId(),
        "shiftNumber": 2,
        "startedAt": started,
        "endedAt": started + timedelta(seconds=20 if attempts == 1 else 35),
        "status": status,
        "attempts": attempts,
    }


@pytest.fixture
def workforce_db():
    client = get_db().client
    name = "mip_demo_workforce_test"
    client.drop_database(name)
    db = client[name]
    yield db
    client.drop_database(name)


def test_privacy_contract_rejects_personal_and_non_synthetic_documents():
    with pytest.raises(ValueError):
        validate_synthetic({"contractVersion": EVENT_VERSION, "synthetic": False}, EVENT_VERSION)
    with pytest.raises(ValueError):
        validate_synthetic({
            "contractVersion": EVENT_VERSION,
            "synthetic": True,
            "metadata": {"email": "person@example.com"},
        }, EVENT_VERSION)


def test_streaming_rejects_workforce_documents_outside_demo():
    db = get_db().client["mip_not_demo_workforce_test"]
    try:
        with pytest.raises(RuntimeError):
            IncrementalIngestor(db)._apply({
                "collection": EVENTS_COLLECTION,
                "operation": "upsert",
                "document": {
                    "_id": "event",
                    "contractVersion": EVENT_VERSION,
                    "synthetic": True,
                },
            })
    finally:
        db.client.drop_database(db.name)


def test_operator_signal_is_not_misclassified_as_station_wide(workforce_db):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    station = ObjectId()
    events = []
    for operator_index in range(3):
        for index in range(30):
            events.append(_event(
                f"anonymous_operator_{operator_index}",
                station,
                index,
                attempts=2 if operator_index == 0 else 1,
                started=now + timedelta(minutes=index),
            ))
    workforce_db[EVENTS_COLLECTION].insert_many(events)

    rows = run_tool(workforce_db, "operator_station_comparison", {"limit": 20}).rows

    assert rows
    assert any(row["classification"] == "operator_specific" for row in rows)
    assert not any(row["classification"] == "station_wide" for row in rows)

    selected = run_tool(workforce_db, "operator_station_comparison", {
        "operator_id": "anonymous_operator_0", "station_id": str(station), "limit": 20,
    }).rows
    assert selected
    assert all(
        row.get("classification") != "operator_specific"
        or row["operatorId"] == "anonymous_operator_0"
        for row in selected
    )


def test_station_signal_requires_multiple_affected_operators(workforce_db):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    station = ObjectId()
    workforce_db[EVENTS_COLLECTION].insert_many([
        _event(
            f"anonymous_operator_{operator}",
            station,
            index,
            attempts=2,
            started=now + timedelta(minutes=index),
        )
        for operator in range(3)
        for index in range(30)
    ])

    rows = run_tool(workforce_db, "operator_station_comparison", {"limit": 20}).rows

    assert any(
        row["classification"] == "station_wide"
        and row["affectedOperatorCount"] >= 3
        for row in rows
    )


def test_intervention_follow_up_detects_improvement(workforce_db):
    station = ObjectId()
    at = datetime.now(timezone.utc).replace(tzinfo=None)
    operator = "anonymous_operator_training"
    intervention_id = "synthetic_intervention"
    workforce_db[INTERVENTIONS_COLLECTION].insert_one({
        "_id": intervention_id,
        "contractVersion": INTERVENTION_VERSION,
        "synthetic": True,
        "operatorId": operator,
        "interventionType": "targeted_training",
        "stepName": "precision_assembly",
        "stationId": station,
        "occurredAt": at,
        "evaluationWindowDays": 14,
    })
    workforce_db[EVENTS_COLLECTION].insert_many([
        _event(
            operator,
            station,
            index,
            attempts=2 if before else 1,
            started=at + timedelta(hours=(-40 + index) if before else (1 + index)),
        )
        for before in (True, False)
        for index in range(30)
    ])

    row = run_tool(workforce_db, "intervention_follow_up", {"limit": 5}).rows[0]

    assert row["sufficientEvidence"] is True
    assert row["outcome"] == "improved"
    assert row["retryRateDelta"] == -1
