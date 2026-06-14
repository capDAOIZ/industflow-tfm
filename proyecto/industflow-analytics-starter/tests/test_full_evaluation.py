import pytest
from fastapi.testclient import TestClient

from industflow_starter.api import app
from industflow_starter.chat_evaluation import CASES_V3
from industflow_starter.db import get_db
from industflow_starter.full_evaluation import FullEvaluationService


def test_conversational_benchmark_v3_has_required_coverage():
    assert 250 <= len(CASES_V3) <= 300
    assert {case.language for case in CASES_V3} == {"en", "es"}
    assert {"security", "follow_up", "incidents", "workforce"}.issubset(
        {case.category for case in CASES_V3}
    )
    assert sum(case.split == "generalization" for case in CASES_V3) >= 150
    assert any(case.category == "query_injection" for case in CASES_V3)


@pytest.mark.integration
def test_full_evaluation_persists_exports_and_accepts_real_feedback(preserve_internal_memory):
    db = get_db()
    result = FullEvaluationService(db).run()
    assert result["status"] == "technical_pass_human_pending", result["checks"]
    assert result["score"]["technical"] == 100
    assert result["score"]["overall"] is None
    assert result["usability"]["status"] == "pending"
    assert result["metrics"]["conversationalGeneralization"] >= .90
    assert result["metrics"]["entityResolutionAccuracy"] >= .95
    assert result["metrics"]["entityResolutionVerified"] is True
    assert result["metrics"]["directMongoQueryRejected"] is True
    assert result["metrics"]["ollamaProbeWithin45Seconds"] is True
    assert result["checks"]["ollamaFallbackWithin45Seconds"] is True
    assert "Conversational tool-selection accuracy" in FullEvaluationService(db).export_markdown(result["_id"])

    with TestClient(app) as client:
        assert client.get("/api/evaluations/latest").json()["_id"] == result["_id"]
        feedback = {
            "participantId": "participant_test", "tasksCompleted": 7, "durationMinutes": 12,
            "answerComprehension": 5, "problemIdentification": 5, "incidentClarity": 5,
            "evidenceTrust": 5, "navigationEase": 5, "perceivedUsefulness": 5,
            "interpretedCorrelationAsCausality": False,
        }
        response = client.post(f"/api/evaluations/{result['_id']}/usability-feedback", json=feedback)
        assert response.status_code == 200
        assert client.get(f"/api/evaluations/{result['_id']}/export").status_code == 200
