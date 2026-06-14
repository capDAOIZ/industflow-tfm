from industflow_starter.domain import (
    ELIGIBLE_FIRST_ATTEMPT_FILTER,
    KPIS,
    MAX_OPERATIONAL_CYCLE_SECONDS,
    OBSERVED_SHIFT_FILTER,
    VALID_OPERATIONAL_CYCLE_FILTER,
    semantic_catalog,
)


def test_semantic_catalog_contains_core_kpis():
    names = {kpi.name for kpi in KPIS}

    assert {
        "scrap_rate",
        "first_pass_yield",
        "rework_rate",
        "creating_fulfillment",
        "downtime_minutes",
        "operational_cycle_time",
    } <= names


def test_filters_encode_conservative_eligibility_rules():
    assert OBSERVED_SHIFT_FILTER["deleted"] is False
    assert ELIGIBLE_FIRST_ATTEMPT_FILTER["stepData.0"]["$exists"] is True
    assert MAX_OPERATIONAL_CYCLE_SECONDS == 8 * 60 * 60
    assert "$expr" in VALID_OPERATIONAL_CYCLE_FILTER


def test_semantic_catalog_is_machine_readable():
    catalog = semantic_catalog()

    assert catalog["entities"]
    assert catalog["kpis"]
    assert catalog["rules"]["observed_shift_filter"] == OBSERVED_SHIFT_FILTER
