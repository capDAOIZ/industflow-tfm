import pytest

from industflow_starter.db import get_db
from industflow_starter.evaluation import EVALUATIONS_COLLECTION, SystemEvaluator
from industflow_starter.observer import FINDINGS_COLLECTION


@pytest.mark.integration
def test_repeatable_system_evaluation_passes_and_persists(preserve_internal_memory):
    db = get_db()
    db[EVALUATIONS_COLLECTION].drop()

    result = SystemEvaluator(db).run()
    document = SystemEvaluator(db).get(result.evaluation_id)

    assert result.passed is True
    assert result.score == 1.0
    assert document["metrics"]["security_block_rate"] == 1.0
    assert document["metrics"]["numeric_fidelity"] == 1.0
    assert document["humanFeedback"]["status"] == "pending"

    fingerprint = db[FINDINGS_COLLECTION].find_one({})["fingerprint"]
    feedback = SystemEvaluator(db).add_feedback(
        result.evaluation_id,
        fingerprint,
        useful=True,
        false_positive=False,
        action_taken="Reviewed with production owner",
    )
    assert feedback["useful"] is True
