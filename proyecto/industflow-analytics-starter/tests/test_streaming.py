from datetime import datetime, timezone

import pytest

from industflow_starter.streaming import IMPACTED_TOOLS, STREAM_CONTRACT_VERSION, validate_event


def test_incremental_metric_impact_map_includes_new_tools():
    assert "production_output" in IMPACTED_TOOLS["products"]
    assert "first_pass_yield" in IMPACTED_TOOLS["products.steps"]
    assert "downtime_proxy" in IMPACTED_TOOLS["workshifts"]


def test_validate_event_normalizes_contract_and_preserves_occurred_at():
    occurred_at = datetime(2026, 6, 9, tzinfo=timezone.utc)
    event = validate_event({
        "source": "line-a",
        "partition": "products",
        "sequence": 1,
        "collection": "products",
        "operation": "upsert",
        "document": {"_id": "product-1"},
        "occurredAt": occurred_at,
    })

    assert event["contractVersion"] == STREAM_CONTRACT_VERSION
    assert event["occurredAt"] == occurred_at
    assert event["eventId"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"collection": "unknown"},
        {"operation": "drop"},
        {"sequence": 0},
        {"document": {}},
    ],
)
def test_validate_event_rejects_unsafe_or_invalid_events(overrides):
    raw = {
        "sequence": 1,
        "collection": "products",
        "operation": "upsert",
        "document": {"_id": "product-1"},
        **overrides,
    }

    with pytest.raises(ValueError):
        validate_event(raw)


def test_generated_event_id_is_deterministic():
    raw = {
        "source": "source",
        "partition": "0",
        "sequence": 1,
        "collection": "stations",
        "operation": "upsert",
        "document": {"_id": "station-1", "name": "A"},
    }

    assert validate_event(raw)["eventId"] == validate_event(raw)["eventId"]
