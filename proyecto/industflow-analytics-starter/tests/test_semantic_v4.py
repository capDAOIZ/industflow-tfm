from fastapi.testclient import TestClient

from industflow_starter.api import app
from industflow_starter.chat import ConversationalAgent, _deterministic_plan
from industflow_starter.conversational_v4 import CASES_V4
from industflow_starter.semantic_retrieval import QueryResolution, SemanticCapabilityService
from industflow_starter.db import get_db


def test_query_resolution_v2_contract_and_v4_size():
    value = QueryResolution(intent="production_output", confidence=.9, source="embedding")
    assert value.contract_version == "query_resolution_v2"
    assert len(CASES_V4) >= 500


def test_new_metrics_and_multi_metric_planning_are_safe():
    assert _deterministic_plan("Show first pass yield", "en", {}).tools[0].parameters["metric"] == "first_pass_yield"
    assert _deterministic_plan("Show production output", "en", {}).tools[0].parameters["metric"] == "production_output"
    assert _deterministic_plan("Show downtime", "en", {}).tools[0].parameters["metric"] == "downtime_proxy"
    multi = _deterministic_plan("Compare production output and first pass yield", "en", {})
    assert 1 < len(multi.tools) <= 3
    assert all(tool.name == "analytical_query" for tool in multi.tools)


def test_capability_api_and_local_search():
    db = get_db()
    service = SemanticCapabilityService(db, "http://127.0.0.1:11434")
    service.seed(include_embeddings=False)
    matches = service.search("right first time quality", persist=True)
    assert matches and matches[0]["intent"] == "first_pass_yield"
    client = TestClient(app)
    assert client.get("/api/chat/capabilities").status_code == 200


def test_low_confidence_semantic_request_abstains_without_tools():
    agent = ConversationalAgent(get_db(), use_llm=True)
    plan, mode, _ = agent._plan("weather tomorrow", "en", {})
    assert plan.intent == "unsupported"
    assert plan.tools == []
    assert "abstention" in mode
