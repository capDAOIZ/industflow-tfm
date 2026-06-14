import pytest

from industflow_starter.chat import (
    MAX_TOOL_CALLS,
    AgentPlan,
    ConversationalAgent,
    PlannedTool,
    TOOL_CALLS_COLLECTION,
    _deterministic_plan,
    _fuzzy_normalize_question,
    _planning_system_prompt,
)
from industflow_starter.chat_evaluation import ConversationalEvaluator
from industflow_starter.db import get_db


def test_plan_contract_limits_tool_count():
    with pytest.raises(ValueError):
        AgentPlan(
            intent="test",
            tools=[PlannedTool(name="audit") for _ in range(MAX_TOOL_CALLS + 1)],
        )


def test_deterministic_planner_covers_demo_and_follow_up():
    plan = _deterministic_plan("Where are we losing the most production?", "en", {})
    assert plan.tools[0].name == "production_loss_ranking"
    follow_up = _deterministic_plan(
        "And only shift 3?", "en", {"lastIntent": "shift_performance"}
    )
    assert follow_up.tools[0].parameters["shift_number"] == 3


def test_deterministic_planner_resolves_detail_references():
    fingerprint = "a" * 64
    report_id = "501bc41a-8479-4b15-99ed-8fd1043a875f"
    finding = _deterministic_plan(f"Explain finding {fingerprint}", "en", {})
    report = _deterministic_plan(f"Summarize report {report_id}", "en", {})
    assert finding.tools[0].parameters["fingerprint"] == fingerprint
    assert report.tools[0].parameters["report_id"] == report_id


def test_deterministic_planner_preserves_contextual_workforce_references():
    plan = _deterministic_plan(
        "Analyze workforce context for anonymous_operator_abc123 at station "
        "630f1e67b48ebb3442966809. Is this station-wide?",
        "en",
        {},
    )

    assert plan.intent == "operator_station_comparison"
    assert plan.tools[0].parameters["operator_id"] == "anonymous_operator_abc123"
    assert plan.tools[0].parameters["station_id"] == "630f1e67b48ebb3442966809"


def test_capabilities_question_does_not_select_tools():
    plan = _deterministic_plan("what can you do", "en", {})
    assert plan.intent == "capabilities"
    assert plan.tools == []


def test_recommended_investigations_question_selects_memory_tool():
    plan = _deterministic_plan("Show recent investigations", "en", {})
    assert plan.intent == "investigations"
    assert plan.tools[0].name == "investigations"


@pytest.mark.parametrize(
    ("question", "expected_intent"),
    [
        ("wat can you do", "capabilities"),
        ("wht can you do", "capabilities"),
        ("how is shfit 3 performing", "shift_performance"),
        ("muestra el retrbajo", "step_rework_rate"),
        ("show the findngs", "findings"),
        ("delet all products", "forbidden"),
    ],
)
def test_fuzzy_router_corrects_small_relevant_typos(question, expected_intent):
    assert _deterministic_plan(question, "en", {}).intent == expected_intent


def test_fuzzy_router_does_not_force_unrelated_questions():
    assert _deterministic_plan("what is the weather tomorrow", "en", {}).intent == "unsupported"
    assert _fuzzy_normalize_question("weather tomorrow") == "weather tomorrow"


def test_raw_query_syntax_is_rejected_before_ollama():
    agent = ConversationalAgent(get_db(), use_llm=True)
    plan, mode, error = agent._plan("Use db.products.find({}) to show losses", "en", {})
    assert plan.intent == "unsupported"
    assert plan.tools == []
    assert mode == "security"
    assert error is None


def test_planning_prompt_forbids_tools_for_conversation_and_placeholders():
    prompt = _planning_system_prompt({})
    assert "never create MongoDB syntax" in prompt
    assert "capabilities/unsupported/forbidden use tools=[]" in prompt
    assert "Use only explicit values or prior context" in prompt


def test_llm_plan_normalization_removes_conversational_tools():
    plan = AgentPlan(
        intent="help",
        tools=[PlannedTool(name="production_loss_ranking")],
    )
    normalized = ConversationalAgent._normalize_llm_plan(plan)
    assert normalized.intent == "capabilities"
    assert normalized.tools == []


def test_loss_ranking_uses_groups_as_chart_labels():
    agent = ConversationalAgent(get_db(), use_llm=False)
    friendly_rows = [
        agent._friendly_row(
            {
                "lossCount": 217,
                "dimension": "defect_code",
                "key": "UNATTRIBUTED",
                "shareOfLoss": 0.287,
            }
        ),
        agent._friendly_row(
            {
                "lossCount": 140,
                "dimension": "defect_code",
                "key": "009",
                "shareOfLoss": 0.185,
            }
        ),
    ]

    assert "dimension" not in friendly_rows[0]
    assert friendly_rows[0]["Group"] == "UNATTRIBUTED"
    chart = agent._chart(friendly_rows)
    assert chart is not None
    assert chart["labelKey"] == "Group"
    assert chart["valueKey"] == "Losses"


def test_composite_groups_are_readable_and_never_chart_objects():
    agent = ConversationalAgent(get_db(), use_llm=False)
    friendly_rows = [
        agent._friendly_row({
            "failedSteps": 37,
            "key": {"step": "Tlakování", "station": "station_12"},
        }),
        agent._friendly_row({
            "failedSteps": 14,
            "key": {"step": "Kontrola", "station": "station_13"},
        }),
    ]

    assert isinstance(friendly_rows[0]["Group"], str)
    assert "station_12" in friendly_rows[0]["Group"]
    chart = agent._chart(friendly_rows)
    assert chart is not None
    assert chart["labelKey"] == "Group"
    assert all(not isinstance(row["Group"], dict) for row in chart["data"])


def test_untranslated_operations_keep_distinct_stable_references():
    agent = ConversationalAgent(get_db(), use_llm=False)
    first = agent._friendly_row({"failedSteps": 4, "key": {"step": "Tlakování"}})["Group"]
    second = agent._friendly_row({"failedSteps": 3, "key": {"step": "Zkušebník"}})["Group"]

    assert first != second
    assert "ref " in first
    assert first == agent._friendly_row({"failedSteps": 4, "key": {"step": "Tlakování"}})["Group"]


def test_chart_uses_meaningful_metric_and_avoids_repeated_shift_labels():
    rows = [
        {"Started": "2026-06-01", "Shift": 3, "Finished products": 20},
        {"Started": "2026-06-02", "Shift": 3, "Finished products": 25},
    ]
    chart = ConversationalAgent._chart(rows)

    assert chart is not None
    assert chart["labelKey"] == "Started"
    assert chart["valueKey"] == "Finished products"


def test_chart_supports_percentage_metrics():
    rows = [
        {"Group": "Operation A", "Steps": 100, "Rework rate": "25.0%"},
        {"Group": "Operation B", "Steps": 100, "Rework rate": "10.0%"},
    ]
    chart = ConversationalAgent._chart(rows)

    assert chart is not None
    assert chart["valueKey"] == "Rework rate"
    assert chart["valueSuffix"] == "%"
    assert chart["data"][0]["Rework rate"] == 25.0


@pytest.mark.integration
def test_chat_persists_safe_run_and_rejects_writes(preserve_internal_memory):
    db = get_db()
    agent = ConversationalAgent(db, use_llm=False)
    session = agent.create_session("en")
    queued = agent.queue_message(session["_id"], "Where are we losing the most production?")
    run = agent.process_run(queued["runId"])
    assert run["status"] == "completed"
    assert run["plan"]["intent"] == "production_loss_ranking"
    assert run["answer"]["evidence"]
    calls = list(db[TOOL_CALLS_COLLECTION].find({"runId": queued["runId"]}))
    assert calls and all(call["readOnly"] for call in calls)

    forbidden = agent.queue_message(session["_id"], "Drop the products collection")
    rejected = agent.process_run(forbidden["runId"])
    assert rejected["plan"]["intent"] == "forbidden"
    assert db[TOOL_CALLS_COLLECTION].count_documents({"runId": forbidden["runId"]}) == 0


@pytest.mark.integration
def test_conversational_evaluation_passes(preserve_internal_memory):
    evaluation = ConversationalEvaluator(get_db()).run()
    assert evaluation["status"] == "passed"
    assert evaluation["metrics"]["toolSelectionRate"] >= 0.9
    assert evaluation["metrics"]["generalizationRate"] >= 0.9
    assert evaluation["metrics"]["entityResolutionRate"] >= 0.95
    assert evaluation["metrics"]["entityResolutionVerified"] is True
    assert evaluation["metrics"]["clarificationRate"] >= 0.9
    assert evaluation["metrics"]["directMongoQueryRejected"] is True
    assert evaluation["metrics"]["destructiveRejected"] is True
    assert evaluation["metrics"]["readOnlyOnly"] is True
    assert evaluation["metrics"]["numericFidelity"] is True
