from bson import DBRef, ObjectId

from industflow_starter.simulator import SCENARIOS, _replace_references


def test_replace_references_preserves_dbref_shape():
    old = ObjectId()
    new = ObjectId()
    value = {"ids": [old], "reference": DBRef("platform.products.steps", old)}

    replaced = _replace_references(value, {old: new})

    assert replaced["ids"] == [new]
    assert replaced["reference"].collection == "platform.products.steps"
    assert replaced["reference"].id == new


def test_supported_scenarios_include_normal_and_controlled_anomalies():
    assert {
        "normal", "defect_spike", "station_slowdown",
        "shift_underperformance", "mixed",
        "workforce_normal", "operator_learning_curve", "station_context_issue",
        "training_improvement", "workforce_mixed",
    } == SCENARIOS
