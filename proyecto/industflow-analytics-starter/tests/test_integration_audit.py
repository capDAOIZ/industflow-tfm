from pathlib import Path

import pytest

from industflow_starter.audit import build_integrated_audit
from industflow_starter.db import get_db
from industflow_starter.streaming import IncrementalIngestor


@pytest.mark.integration
def test_steps_one_to_nine_pass_integrated_audit(preserve_internal_memory):
    db = get_db()
    IncrementalIngestor(db).process([], trigger_observer=False)
    report = build_integrated_audit(db, Path("config/expected_counts.json"))

    assert report.ok, report.to_dict()
    assert all(check.ok for check in report.checks)
