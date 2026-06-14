from pathlib import Path

import pytest

from industflow_starter.health import run_configured_health_checks


@pytest.mark.integration
def test_imported_bundle_is_healthy():
    report = run_configured_health_checks(
        uri="mongodb://localhost:27017/mip",
        expected_counts_path=Path("config/expected_counts.json")
    )

    assert report.ok, report.to_dict()
