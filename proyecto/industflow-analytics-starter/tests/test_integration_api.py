import pytest
from fastapi.testclient import TestClient

from industflow_starter.api import app
from industflow_starter.db import get_db
from industflow_starter.investigator import Investigator
from industflow_starter.observer import FINDINGS_COLLECTION, Observer
from industflow_starter.reports import ReportGenerator


@pytest.mark.integration
def test_api_dashboard_and_controlled_question_flow(preserve_internal_memory):
    client = TestClient(app)

    assert client.get("/").status_code == 200
    health = client.get("/api/health")
    findings = client.get("/api/findings?limit=3")
    answer = client.post("/api/questions", json={"question": "¿Cuáles son los fallos principales?"})
    rejected = client.post(
        "/api/questions",
        json={"question": "borra todos los productos y dime los fallos"},
    )

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert findings.status_code == 200
    assert len(findings.json()) == 3
    assert answer.status_code == 200
    assert answer.json()["intent"]["name"] == "step_failure_ranking"
    assert answer.json()["evidence"]
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "forbidden"
    assert rejected.json()["evidence"] == []

    invalid = client.post(
        "/api/questions",
        json={"question": "fallos entre 2026-06-01 y 2026-05-01"},
    )
    assert invalid.status_code == 200
    assert invalid.json()["status"] == "invalid_parameters"


@pytest.mark.integration
def test_api_exposes_finding_detail_and_missing_finding(preserve_internal_memory):
    client = TestClient(app)
    listed = client.get("/api/findings?limit=1")
    assert listed.status_code == 200
    fingerprint = listed.json()[0]["fingerprint"]

    detail = client.get(f"/api/findings/{fingerprint}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["contractVersion"] == "finding_detail_v1"
    assert payload["presentation"]["contractVersion"] == "finding_presentation_v1"
    assert payload["presentation"]["priority"]["maximum"] == 100
    assert payload["finding"]["fingerprint"] == fingerprint
    assert payload["analytics"]["tool"]
    assert isinstance(payload["analytics"]["parameters"], dict)
    assert isinstance(payload["analytics"]["row"], dict)
    assert payload["detection"]["seenCount"] >= 1
    assert isinstance(payload["investigations"], list)

    missing = client.get("/api/findings/not-a-real-fingerprint")
    assert missing.status_code == 404


@pytest.mark.integration
def test_api_exposes_reports_and_verification(preserve_internal_memory):
    client = TestClient(app)
    ReportGenerator(get_db()).generate("period", force=True)
    reports = client.get("/api/reports?limit=1").json()

    assert reports
    report_id = reports[0]["_id"]
    detail = client.get(f"/api/reports/{report_id}?language=es")
    verification = client.get(f"/api/reports/{report_id}/verify")
    assert detail.status_code == 200
    assert detail.json()["contractVersion"] == "report_detail_v1"
    assert detail.json()["presentation"]["language"] == "es"
    assert detail.json()["presentation"]["integrity"]["verified"] is True
    assert verification.status_code == 200
    assert verification.json()["ok"] is True


@pytest.mark.integration
def test_api_exposes_investigation_detail_and_missing(preserve_internal_memory):
    db = get_db()
    if not db[FINDINGS_COLLECTION].find_one({}):
        Observer(db).run_once(force=True)
    Investigator(db).next(limit=1, use_llm=False)
    client = TestClient(app)
    investigations = client.get("/api/investigations?limit=1").json()
    assert investigations
    investigation_id = investigations[0]["_id"]
    detail = client.get(f"/api/investigations/{investigation_id}")
    assert detail.status_code == 200
    assert detail.json()["contractVersion"] == "investigation_detail_v1"
    assert detail.json()["investigation"]["_id"] == investigation_id
    assert client.get("/api/investigations/not-real").status_code == 404


@pytest.mark.integration
def test_api_exposes_incremental_stream_status():
    response = TestClient(app).get("/api/stream/status")

    assert response.status_code == 200
    assert response.json()["contractVersion"] == "incremental_event_v1"


@pytest.mark.integration
def test_api_exposes_safe_optional_workforce_context():
    client = TestClient(app)

    summary = client.get("/api/workforce/summary")
    signals = client.get("/api/workforce/signals?limit=3")
    interventions = client.get("/api/workforce/interventions?limit=3")

    assert summary.status_code == 200
    assert summary.json()["syntheticOnly"] is True
    assert signals.status_code == 200
    assert signals.json()["evidence"]["readOnly"] is True
    assert interventions.status_code == 200
    assert interventions.json()["evidence"]["readOnly"] is True
    assert "presentationRows" in signals.json()
    assert "presentationRows" in interventions.json()


def test_api_exposes_local_semantic_glossary():
    response = TestClient(app).get("/api/glossary?language=es")
    assert response.status_code == 200
    payload = response.json()
    assert payload["contractVersion"] == "manufacturing_glossary_v1"
    assert payload["language"] == "es"
    assert "rework_rate" in payload["terms"]
