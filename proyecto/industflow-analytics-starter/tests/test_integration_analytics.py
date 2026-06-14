import pytest

from industflow_starter.analytics import run_tool
from industflow_starter.db import get_db


@pytest.mark.integration
@pytest.mark.parametrize(
    ("name", "parameters"),
    [
        ("production_loss_ranking", {"dimension": "defect_code", "limit": 10}),
        ("shift_performance", {"limit": 10}),
        ("step_failure_ranking", {"dimension": "step", "limit": 10}),
        ("step_rework_rate", {"dimension": "step", "min_samples": 50, "limit": 10}),
        ("first_pass_yield", {"dimension": "step", "min_samples": 50, "limit": 10}),
        ("production_output", {"dimension": "product_type", "limit": 10}),
        ("downtime_proxy", {"dimension": "line_shift", "limit": 10}),
        ("cycle_time_anomalies", {
            "dimension": "step",
            "min_samples": 50,
            "limit": 10,
        }),
    ],
)
def test_analytics_tools_return_bounded_read_only_evidence(name, parameters):
    result = run_tool(get_db(), name, parameters)

    assert result.tool == name
    assert result.rows
    assert len(result.rows) <= parameters["limit"]
    assert result.evidence["readOnly"] is True
    assert result.evidence["rowCount"] == len(result.rows)


@pytest.mark.integration
def test_loss_ranking_preserves_unattributed_scrap():
    result = run_tool(get_db(), "production_loss_ranking", {
        "dimension": "defect_code",
        "limit": 100,
    })

    assert any(row["key"] == "UNATTRIBUTED" for row in result.rows)


@pytest.mark.integration
def test_tool_date_filters_are_applied():
    result = run_tool(get_db(), "shift_performance", {
        "start": "2026-05-28T00:00:00",
        "end": "2026-05-30T00:00:00",
        "limit": 100,
    })

    assert result.rows
    assert all(
        row["startedAt"] >= result.parameters["start"]
        and row["startedAt"] < result.parameters["end"]
        for row in result.rows
    )
