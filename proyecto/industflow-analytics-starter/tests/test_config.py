from pathlib import Path

import pytest

from industflow_starter.config import get_settings


def test_settings_use_environment(monkeypatch):
    monkeypatch.setenv("MONGO_URI", "mongodb://example:27017/testdb")
    monkeypatch.setenv("MIP_DATA_DIR", "custom-data")
    monkeypatch.setenv("MIP_EXPECTED_COUNTS", "custom-counts.json")
    monkeypatch.setenv("MIP_MONGO_TIMEOUT_MS", "1234")
    monkeypatch.setenv("MIP_QUERY_TIMEOUT_MS", "5678")
    monkeypatch.setenv("MIP_OBSERVER_INTERVAL_SECONDS", "60")
    monkeypatch.setenv("MIP_OBSERVER_LOOKBACK_DAYS", "14")

    settings = get_settings()

    assert settings.mongo_uri == "mongodb://example:27017/testdb"
    assert settings.data_dir == Path("custom-data")
    assert settings.expected_counts_path == Path("custom-counts.json")
    assert settings.mongo_timeout_ms == 1234
    assert settings.query_timeout_ms == 5678
    assert settings.observer_interval_seconds == 60
    assert settings.observer_lookback_days == 14


def test_invalid_operational_configuration_fails_clearly(monkeypatch):
    monkeypatch.setenv("MIP_LOG_LEVEL", "LOUD")
    with pytest.raises(ValueError, match="MIP_LOG_LEVEL"):
        get_settings()
