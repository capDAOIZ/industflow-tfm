from datetime import datetime

import pytest

from industflow_starter.analytical_query import (
    AnalyticalQueryPlan,
    resolve_analytical_question,
)
from industflow_starter.analytics import AnalyticsInputError, run_tool
from industflow_starter.chat import ConversationalAgent, _deterministic_plan
from industflow_starter.db import get_db


def test_resolves_comparison_grouping_and_relative_period():
    result = resolve_analytical_question(
        "Compare rework by station last week with the previous period",
        now=datetime(2026, 6, 11),
    )
    assert result.plan
    assert result.plan.metric == "rework_rate"
    assert result.plan.group_by == "station"
    assert result.plan.comparison == "previous_period"
    assert result.plan.start == datetime(2026, 6, 4)
    assert result.plan.end == datetime(2026, 6, 11)


def test_ambiguous_performance_requests_clarification():
    result = resolve_analytical_question("How is performance?")
    assert result.clarification_needed is True
    assert result.plan is None


def test_unsupported_cross_dimension_filter_is_explained():
    result = resolve_analytical_question(
        "Compare failures of night shifts on Line 2 with the previous month"
    )
    assert result.clarification_needed is True
    assert "does not reliably link" in result.clarification_question


def test_composite_question_uses_safe_analytical_query():
    plan = _deterministic_plan(
        "Compare rework by station last week with the previous period", "en", {}
    )
    assert plan.intent == "analytical_query"
    assert plan.tools[0].name == "analytical_query"
    assert "pipeline" not in plan.tools[0].parameters


def test_explicit_new_metric_does_not_inherit_incompatible_grouping():
    result = resolve_analytical_question(
        "Compare shift 3 performance on Line 2 this month with the previous period",
        {"lastIntent": "analytical_query", "lastParameters": {
            "metric": "rework_rate", "group_by": "station",
        }},
    )
    assert result.plan
    assert result.plan.metric == "shift_fulfillment"
    assert result.plan.group_by == "shift"
    assert result.plan.line_ref == "line_2"
    assert result.plan.shift_number == 3


def test_complete_explicit_question_does_not_inherit_old_filters():
    result = resolve_analytical_question(
        'Compare rework for operation "tisk" last week',
        {"lastIntent": "analytical_query", "lastParameters": {
            "metric": "rework_rate", "group_by": "step", "product_ref": "prod_1",
        }},
    )
    assert result.plan
    assert result.plan.step_name == "tisk"
    assert result.plan.product_ref is None


def test_resolves_product_and_named_operation_filters():
    product = resolve_analytical_question(
        "Which step caused most rework on Product prod_1?"
    )
    operation = resolve_analytical_question(
        'Compare rework for operation "tisk" last week'
    )
    assert product.plan
    assert product.plan.product_ref == "prod_1"
    assert product.plan.group_by == "step"
    assert operation.plan
    assert operation.plan.step_name == "tisk"


def test_contract_rejects_unapproved_metric():
    with pytest.raises(ValueError):
        AnalyticalQueryPlan(metric="arbitrary_mongo_query")


@pytest.mark.integration
def test_analytical_query_executes_only_delegated_read_only_tools():
    result = run_tool(get_db(), "analytical_query", {
        "metric": "rework_rate",
        "group_by": "station",
        "start": "2026-05-01",
        "end": "2026-06-01",
        "comparison": "previous_period",
        "limit": 3,
    })
    assert result.evidence["readOnly"] is True
    assert result.evidence["delegatedTools"] == ["step_rework_rate"]
    assert all("currentValue" in row and "previousValue" in row for row in result.rows)


@pytest.mark.integration
def test_analytical_query_rejects_unknown_entity():
    with pytest.raises(AnalyticsInputError):
        run_tool(get_db(), "analytical_query", {
            "metric": "shift_fulfillment",
            "group_by": "shift",
            "line_ref": "line_that_does_not_exist",
        })


@pytest.mark.integration
def test_analytical_query_resolves_and_filters_exact_product_and_operation():
    db = get_db()
    result = run_tool(db, "analytical_query", {
        "metric": "rework_rate",
        "group_by": "step",
        "product_ref": "prod_1",
        "step_name": "tisk",
        "min_samples": 1,
        "limit": 3,
    })
    assert result.evidence["readOnly"] is True
    assert result.parameters["product_ref"] == "prod_1"
    assert result.parameters["step_name"] == "tisk"
    step_ids = [
        step_id
        for product in db.products.find({"deleted": False, "abas": "prod_1"}, {"steps": 1})
        for step_id in product.get("steps", [])
    ]
    expected = db["products.steps"].count_documents({
        "_id": {"$in": step_ids},
        "deleted": False,
        "stepData.0": {"$exists": True},
        "persistedStepDefinition.name": "tisk",
    })
    actual = next((row["steps"] for row in result.rows if row["key"] == "tisk"), 0)
    assert actual == expected


@pytest.mark.integration
def test_chat_persists_composed_context_for_follow_up(preserve_internal_memory):
    agent = ConversationalAgent(get_db(), use_llm=False)
    session = agent.create_session("en")
    first = agent.queue_message(
        session["_id"],
        "Compare rework by station last week with the previous period",
    )
    first_run = agent.process_run(first["runId"])
    assert first_run["status"] == "completed"
    assert first_run["plan"]["intent"] == "analytical_query"
    follow_up = agent.queue_message(session["_id"], "Now group it by operation")
    follow_up_run = agent.process_run(follow_up["runId"])
    assert follow_up_run["status"] == "completed"
    assert follow_up_run["plan"]["tools"][0]["parameters"]["group_by"] == "step"


@pytest.mark.integration
def test_chat_turns_unknown_named_entity_into_controlled_clarification(preserve_internal_memory):
    agent = ConversationalAgent(get_db(), use_llm=False)
    session = agent.create_session("en")
    queued = agent.queue_message(
        session["_id"],
        "Which step caused most rework on Product product_that_does_not_exist?",
    )
    run = agent.process_run(queued["runId"])
    assert run["status"] == "completed"
    assert run["plan"]["clarification_needed"] is True
    assert "could not resolve" in run["answer"]["summary"].lower()
    assert run["answer"]["evidence"] == []
