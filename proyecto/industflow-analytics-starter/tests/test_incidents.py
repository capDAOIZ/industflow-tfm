from copy import deepcopy

import pytest

from industflow_starter.incidents import (
    INCIDENTS_COLLECTION, INVESTIGATIONS_COLLECTION, PLANS_COLLECTION, IncidentService,
)
from industflow_starter.db import get_db
from industflow_starter.observer import FINDINGS_COLLECTION, Observer


@pytest.mark.integration
def test_incidents_cover_findings_once_and_preserve_evidence(preserve_internal_memory):
    db = get_db()
    for name in (INCIDENTS_COLLECTION, INVESTIGATIONS_COLLECTION, PLANS_COLLECTION):
        db[name].drop()
    Observer(db).run_once(force=True)
    before = {
        item["fingerprint"]: deepcopy(item)
        for item in db[FINDINGS_COLLECTION].find({"status": "open"})
    }
    service = IncidentService(db)
    first = service.rebuild()
    memberships = [
        fingerprint for incident in service.list(100)
        for fingerprint in incident["findingFingerprints"]
    ]
    assert sorted(memberships) == sorted(before)
    assert len(memberships) == len(set(memberships))
    assert first["findingsPreserved"] is True
    assert before == {
        item["fingerprint"]: item
        for item in db[FINDINGS_COLLECTION].find({"status": "open"})
    }
    keys = [(item["_id"], item["findingFingerprints"]) for item in service.list(100)]
    for incident in service.list(100):
        assert len(incident.get("suggestedRelations", [])) <= 4
        for relation in incident.get("suggestedRelations", []):
            assert relation["title"]
            assert relation["context"] is not None
            assert relation["correlationBasis"]
    service.rebuild()
    assert keys == [(item["_id"], item["findingFingerprints"]) for item in service.list(100)]


@pytest.mark.integration
def test_incident_investigation_plan_validation_and_resolution_require_confirmation(
    preserve_internal_memory,
):
    db = get_db()
    Observer(db).run_once(force=True)
    service = IncidentService(db)
    service.rebuild()
    incident = next(item for item in service.list(100) if service.plan_proposal(item["_id"]))
    investigation = service.investigate(incident["_id"])
    assert len(investigation["toolRuns"]) <= 3
    assert all(run["evidence"]["readOnly"] is True for run in investigation["toolRuns"])
    with pytest.raises(ValueError, match="explicit confirmation"):
        service.create_plan(incident["_id"], False)
    plan = service.create_plan(incident["_id"], True)
    assert len(plan["baselines"]) <= 3
    validation = service.validate(incident["_id"])
    assert all(metric["readOnly"] is True for metric in validation["metrics"])
    with pytest.raises(ValueError, match="explicit confirmation"):
        service.update_status(incident["_id"], "resolved", False)
    assert service.update_status(incident["_id"], "resolved", True)["status"] == "resolved"
