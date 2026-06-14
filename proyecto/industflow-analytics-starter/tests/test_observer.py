from datetime import datetime

from industflow_starter.analytics import ToolResult
from industflow_starter.observer import candidates_from_result


def _result(tool, rows, warnings=None):
    return ToolResult(
        tool=tool,
        parameters={"start": datetime(2026, 5, 1), "end": datetime(2026, 6, 1)},
        rows=rows,
        evidence={"collection": "test", "readOnly": True},
        warnings=warnings or [],
    )


def test_loss_candidates_apply_threshold_and_priority():
    candidates = candidates_from_result(_result("production_loss_ranking", [
        {"key": "009", "lossCount": 100, "shareOfLoss": 0.4},
        {"key": "small", "lossCount": 2, "shareOfLoss": 0.01},
    ]))

    assert len(candidates) == 1
    assert candidates[0].finding_type == "loss_concentration"
    assert candidates[0].priority > 0


def test_observer_candidates_preserve_tool_warnings():
    candidates = candidates_from_result(_result(
        "cycle_time_anomalies",
        [{"key": "step", "samples": 100, "tailRatio": 20}],
        ["not causal"],
    ))

    assert candidates[0].limitations == ["not causal"]


def test_non_relevant_rows_do_not_become_findings():
    assert candidates_from_result(_result(
        "step_rework_rate",
        [{"key": "step", "steps": 100, "retriedSteps": 5, "reworkRate": 0.05}],
    )) == []
