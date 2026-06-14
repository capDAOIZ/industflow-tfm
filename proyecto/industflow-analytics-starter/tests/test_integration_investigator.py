import pytest

from industflow_starter.db import get_db
from industflow_starter.investigator import (
    AGENT_RUNS_COLLECTION,
    INVESTIGATIONS_COLLECTION,
    Investigator,
)
from industflow_starter.observer import FINDINGS_COLLECTION, Observer


@pytest.mark.integration
def test_investigator_persists_evidence_and_deduplicates(preserve_internal_memory):
    db = get_db()
    db[INVESTIGATIONS_COLLECTION].drop()
    db[AGENT_RUNS_COLLECTION].drop()
    if not db[FINDINGS_COLLECTION].find_one({}):
        Observer(db).run_once(force=True)

    investigator = Investigator(db)
    first = investigator.next(limit=1, use_llm=False)[0]
    second = investigator.next(limit=1, use_llm=False)[0]
    document = db[INVESTIGATIONS_COLLECTION].find_one({
        "findingFingerprint": first.finding_fingerprint,
    })

    assert first.status in {"completed", "insufficient_evidence"}
    assert first.tool_runs > 0
    assert document["limitations"]
    assert all(run["evidence"]["readOnly"] for run in document["toolRuns"])
    assert document["llmDraft"] is None
    assert "resultados estructurados" in document["narrative"]
    assert second.status == "already_investigated"
    assert db[INVESTIGATIONS_COLLECTION].count_documents({}) == 1
