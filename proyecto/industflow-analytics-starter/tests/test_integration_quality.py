import pytest

from industflow_starter.db import get_db
from industflow_starter.quality import build_quality_report
from industflow_starter.queries import (
    downtime_by_reason,
    first_pass_yield,
    loss_by_defect,
    shift_comparison,
    step_cycle_time,
)


@pytest.mark.integration
def test_supplied_bundle_passes_structural_quality_contract():
    report = build_quality_report(get_db())

    assert report.ok, report.to_dict()
    names = {finding.name for finding in report.findings}
    assert "workshifts_scheduled_only" in names
    assert "negative_cycle_time" in names


@pytest.mark.integration
def test_canonical_queries_use_domain_eligibility_rules():
    db = get_db()

    shifts = shift_comparison(db, limit=400)
    assert shifts
    assert all(
        row["created"] > 0 or row["finished"] > 0 or row["downtimeMinutes"] > 0
        for row in shifts
    )

    fpy = first_pass_yield(db)
    assert fpy
    assert all(0 <= row["fpy"] <= 1 for row in fpy)

    cycles = step_cycle_time(db)
    assert cycles
    assert all(0 <= row["avgSec"] <= 8 * 60 * 60 for row in cycles)

    assert downtime_by_reason(db)
    defects = loss_by_defect(db, limit=20)
    assert any(row.get("entityType") == "product" for row in defects)
