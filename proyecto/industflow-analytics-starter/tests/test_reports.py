from datetime import datetime, timezone

import pytest

from industflow_starter.reports import _canonical_hash, _window


def test_integrity_hash_is_stable_across_mongo_datetime_conversion():
    aware = {"when": datetime(2026, 6, 1, tzinfo=timezone.utc)}
    mongo_style = {"when": datetime(2026, 6, 1)}

    assert _canonical_hash(aware) == _canonical_hash(mongo_style)


def test_report_window_rejects_invalid_type():
    with pytest.raises(ValueError):
        _window(None, "invalid")
