import pytest

from industflow_starter.db import get_db
from industflow_starter.observer import (
    CHECKPOINTS_COLLECTION,
    FINDINGS_COLLECTION,
    OBSERVATION_PLAN,
    RUNS_COLLECTION,
    Observer,
)


@pytest.mark.integration
def test_observer_checkpoint_and_deduplication_cycle(preserve_internal_memory):
    db = get_db()
    for collection in (CHECKPOINTS_COLLECTION, FINDINGS_COLLECTION, RUNS_COLLECTION):
        db[collection].drop()

    observer = Observer(db)
    first = observer.run_once()
    second = observer.run_once()
    forced = observer.run_once(force=True)

    assert first.status == "completed"
    assert first.tool_runs == len(OBSERVATION_PLAN)
    assert first.new_findings > 0
    assert second.status == "no_changes"
    assert second.run_id is None
    assert forced.status == "completed"
    assert forced.new_findings == 0
    assert forced.repeated_findings == first.candidates
    assert db[FINDINGS_COLLECTION].count_documents({}) == first.new_findings
    assert observer.status()["openFindings"] == first.new_findings
