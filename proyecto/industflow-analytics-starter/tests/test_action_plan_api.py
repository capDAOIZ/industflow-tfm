from fastapi.testclient import TestClient

from industflow_starter.action_plans import ACTION_PLANS_COLLECTION, METRICS
from industflow_starter.api import app
from industflow_starter.db import get_db
from industflow_starter.observer import FINDINGS_COLLECTION, Observer


def test_action_plan_api_requires_confirmation_and_exposes_lifecycle(preserve_internal_memory):
    db = get_db()
    db[ACTION_PLANS_COLLECTION].drop()
    Observer(db).run_once(force=True)
    finding = db[FINDINGS_COLLECTION].find_one({"finding_type": {"$in": list(METRICS)}})
    assert finding
    with TestClient(app) as client:
        rejected = client.post("/api/action-plans", json={
            "finding_fingerprint": finding["fingerprint"], "confirmed": False,
        })
        assert rejected.status_code == 400

        created = client.post("/api/action-plans", json={
            "finding_fingerprint": finding["fingerprint"], "confirmed": True,
        })
        assert created.status_code == 200
        plan_id = created.json()["_id"]
        assert client.get("/api/action-plans").json()[0]["_id"] == plan_id
        assert client.patch(f"/api/action-plans/{plan_id}/status", json={
            "status": "in_progress",
        }).status_code == 200
        validation = client.post(f"/api/action-plans/{plan_id}/validate")
        assert validation.status_code == 200
        assert validation.json()["readOnly"] is True
        completed = client.patch(f"/api/action-plans/{plan_id}/status", json={
            "status": "completed",
        })
        assert completed.status_code == 200
        assert client.get(f"/api/action-plans/{plan_id}").json()["verification"]["ok"] is True
