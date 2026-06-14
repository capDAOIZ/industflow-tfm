from datetime import datetime

import pytest

from industflow_starter.cli import _analysis_parameters
from industflow_starter.analytics import (
    AnalyticsInputError,
    list_tools,
    normalize_common_parameters,
    run_tool,
    validate_read_only_pipeline,
)


def test_common_parameters_normalize_dates_and_limit():
    params = normalize_common_parameters({
        "start": "2026-05-01T00:00:00Z",
        "end": "2026-06-01T00:00:00Z",
        "limit": "10",
    })

    assert params["start"] == datetime(2026, 5, 1)
    assert params["end"] == datetime(2026, 6, 1)
    assert params["limit"] == 10


@pytest.mark.parametrize("limit", [0, 101, "bad"])
def test_common_parameters_reject_invalid_limits(limit):
    with pytest.raises(AnalyticsInputError):
        normalize_common_parameters({"limit": limit})


def test_common_parameters_reject_large_or_reversed_date_ranges():
    with pytest.raises(AnalyticsInputError):
        normalize_common_parameters({"start": "2026-06-01", "end": "2026-05-01"})
    with pytest.raises(AnalyticsInputError):
        normalize_common_parameters({"start": "2020-01-01", "end": "2026-01-01"})


def test_pipeline_validator_rejects_write_stages_in_nested_pipelines():
    validate_read_only_pipeline([{"$match": {"deleted": False}}])

    with pytest.raises(AnalyticsInputError):
        validate_read_only_pipeline([{"$merge": "unsafe"}])
    with pytest.raises(AnalyticsInputError):
        validate_read_only_pipeline([{"$lookup": {"pipeline": [{"$out": "unsafe"}]}}])


def test_tool_registry_has_stable_contracts():
    tools = list_tools()

    assert {tool["name"] for tool in tools} == {
        "analytical_query",
        "production_loss_ranking",
        "shift_performance",
        "step_failure_ranking",
        "step_rework_rate",
        "cycle_time_anomalies",
        "operator_context_performance",
        "operator_station_comparison",
        "intervention_follow_up",
        "first_pass_yield",
        "production_output",
        "downtime_proxy",
    }
    composed = next(tool for tool in tools if tool["name"] == "analytical_query")
    assert "metric" in composed["parameters"]
    assert "pipeline" not in composed["parameters"]
    assert all(tool["description"] and tool["parameters"] for tool in tools)


def test_cli_parameter_overrides_support_powershell_friendly_values():
    class Args:
        params = None
        param = ["dimension=step_station", "limit=5", "enabled=true"]

    assert _analysis_parameters(Args()) == {
        "dimension": "step_station",
        "limit": 5,
        "enabled": True,
    }


def test_tool_contract_rejects_unknown_tool_and_parameters():
    with pytest.raises(AnalyticsInputError):
        run_tool(None, "unknown")
    with pytest.raises(AnalyticsInputError):
        run_tool(None, "production_loss_ranking", {"unexpected": True})
