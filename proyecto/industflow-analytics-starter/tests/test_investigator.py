from industflow_starter.investigator import build_plan


def _finding(finding_type, subject):
    return {
        "finding_type": finding_type,
        "subject": subject,
        "evidence": {"parameters": {
            "start": "2026-05-01T00:00:00",
            "end": "2026-06-01T00:00:00",
        }},
    }


def test_step_investigation_drills_into_subject_with_registered_tools():
    plan = build_plan(_finding("cycle_time_long_tail", {
        "step": "Assembly",
        "station": "684000000000000000000001",
    }))

    assert {call.tool for call in plan.tool_calls} == {
        "step_failure_ranking",
        "step_rework_rate",
        "cycle_time_anomalies",
    }
    assert all(call.parameters["step_name"] == "Assembly" for call in plan.tool_calls)
    assert all(call.parameters["station_id"] for call in plan.tool_calls)


def test_loss_investigation_compares_three_dimensions():
    plan = build_plan(_finding("loss_concentration", "009"))

    assert [call.parameters["dimension"] for call in plan.tool_calls] == [
        "defect_code",
        "product_type",
        "creation_station",
    ]
