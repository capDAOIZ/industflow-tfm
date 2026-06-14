from copy import deepcopy
from uuid import uuid4

import pytest

from industflow_starter.action_plans import (
    ACTION_PLANS_COLLECTION,
    METRICS,
    TEMPLATES,
    ActionPlanService,
    proposal_for_finding,
)
from industflow_starter.analytics import run_tool
from industflow_starter.db import get_db
from industflow_starter.observer import FINDINGS_COLLECTION, Observer
from industflow_starter.chat import _deterministic_plan


def _finding(finding_type: str, metric: str) -> dict:
    return {
        "fingerprint": "a" * 64,
        "finding_type": finding_type,
        "summary": "Observed evidence requires operational validation.",
        "limitations": ["No causality is demonstrated."],
        "evidence": {
            "tool": "production_loss_ranking",
            "parameters": {"dimension": "defect_code", "limit": 20},
            "row": {"key": "001", metric: 0.5, "lossCount": 20},
        },
    }


def test_every_finding_type_has_a_deterministic_non_causal_proposal():
    for finding_type, (metric, _) in METRICS.items():
        proposal = proposal_for_finding(_finding(finding_type, metric))
        assert proposal["ownerRole"] in {
            "production_owner", "quality", "maintenance",
            "process_engineering", "training_support",
        }
        assert 3 <= len(proposal["steps"]) <= 5
        assert proposal["baseline"]["metric"] == metric
        assert proposal["baseline"]["value"] == 0.5
        assert proposal["classification"] == "decision_support_not_automatic_action"
        assert "causality" in " ".join(proposal["limitations"]).lower()
        assert not {"name", "email", "employeeId"}.intersection(proposal)
    assert set(TEMPLATES) == set(METRICS)


def test_chat_routes_open_action_plan_questions_to_read_only_memory():
    plan = _deterministic_plan("Which action plans remain open?", "en", {})
    assert plan.intent == "action_plans"
    assert plan.tools[0].name == "action_plans"
    assert plan.tools[0].parameters["status"] == "open"


@pytest.mark.integration
def test_action_plan_requires_confirmation_validates_read_only_and_is_tamper_evident(
    preserve_internal_memory,
):
    db = get_db()
    db[ACTION_PLANS_COLLECTION].drop()
    Observer(db).run_once(force=True)
    finding = db[FINDINGS_COLLECTION].find_one({
        "finding_type": {"$in": list(METRICS)},
        "evidence.tool": "production_loss_ranking",
    })
    assert finding
    service = ActionPlanService(db)

    with pytest.raises(ValueError, match="explicit confirmation"):
        service.create(finding["fingerprint"], confirmed=False)

    plan = service.create(finding["fingerprint"], confirmed=True)
    assert plan["baseline"]["row"] == finding["evidence"]["row"]
    assert service.create(finding["fingerprint"], confirmed=True)["_id"] == plan["_id"]
    with pytest.raises(ValueError, match="invalid status transition"):
        service.update_status(plan["_id"], "completed")

    service.update_status(plan["_id"], "in_progress")
    validation = service.validate(plan["_id"])
    assert validation["readOnly"] is True
    assert validation["baselineValue"] == plan["baseline"]["value"]
    assert validation["outcome"] in {
        "improved", "unchanged", "worsened", "insufficient_evidence",
    }
    completed = service.update_status(plan["_id"], "completed")
    assert completed["integrityHash"]
    assert service.verify(plan["_id"])["ok"] is True

    db[ACTION_PLANS_COLLECTION].update_one(
        {"_id": plan["_id"]}, {"$set": {"objective": "tampered"}}
    )
    assert service.verify(plan["_id"])["ok"] is False
