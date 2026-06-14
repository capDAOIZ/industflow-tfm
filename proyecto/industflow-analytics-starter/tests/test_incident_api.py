from fastapi.testclient import TestClient

from industflow_starter.api import app
from industflow_starter.db import get_db
from industflow_starter.incidents import IncidentService
from industflow_starter.observer import Observer


def test_incident_api_exposes_rebuild_detail_and_confirmed_plan(preserve_internal_memory):
    db = get_db()
    Observer(db).run_once(force=True)
    service = IncidentService(db)
    service.rebuild()
    incident = next(item for item in service.list(100) if service.plan_proposal(item["_id"]))
    client = TestClient(app)
    assert client.post("/api/incidents/rebuild").status_code == 200
    assert client.get("/api/incidents").status_code == 200
    detail = client.get(f"/api/incidents/{incident['_id']}")
    assert detail.status_code == 200
    assert detail.json()["findings"]
    assert client.post(f"/api/incidents/{incident['_id']}/action-plan", json={"confirmed": False}).status_code == 400
    assert client.post(f"/api/incidents/{incident['_id']}/action-plan", json={"confirmed": True}).status_code == 200
