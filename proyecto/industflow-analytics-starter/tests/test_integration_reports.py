import pytest

from industflow_starter.db import get_db
from industflow_starter.investigator import Investigator
from industflow_starter.observer import Observer
from industflow_starter.reports import (
    REPORTS_COLLECTION,
    REPORT_RUNS_COLLECTION,
    ReportGenerator,
)


@pytest.mark.integration
def test_report_is_reconstructable_deduplicated_and_tamper_evident(preserve_internal_memory):
    db = get_db()
    db[REPORTS_COLLECTION].drop()
    db[REPORT_RUNS_COLLECTION].drop()
    Observer(db).run_once(force=True)
    Investigator(db).next(limit=1, use_llm=False)
    generator = ReportGenerator(db)

    first = generator.generate("period", limit=10)
    second = generator.generate("period", limit=10)
    verification = generator.verify(first.report_id)

    assert first.findings > 0
    assert first.recommendations == first.findings
    assert first.investigations > 0
    assert second.status == "already_generated"
    assert verification["ok"] is True

    db[REPORTS_COLLECTION].update_one(
        {"_id": first.report_id},
        {"$set": {"summary.openFindingsIncluded": 999}},
    )
    assert generator.verify(first.report_id)["ok"] is False

    generator.generate("period", limit=10, force=True)
    assert generator.verify(first.report_id)["ok"] is True
