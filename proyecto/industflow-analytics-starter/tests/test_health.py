import json

import pytest

from industflow_starter.health import load_expected_counts, run_health_checks
from industflow_starter.importer import INDEX_PLAN


EXPECTED_COUNTS = {
    "defectcode": 21,
    "lines": 4,
    "products": 17607,
    "products.defect_history": 706,
    "products.steps": 486141,
    "stations": 120,
    "workshifts": 348,
}


def _index_names(collection):
    return {
        "_".join(f"{field}_{direction}" for field, direction in keys)
        for keys in INDEX_PLAN.get(collection, [])
    } | {"_id_"}


class FakeAdmin:
    def command(self, name):
        assert name == "ping"
        return {"ok": 1}


class FakeClient:
    admin = FakeAdmin()

    def server_info(self):
        return {"version": "7.0.15"}


class FakeCollection:
    def __init__(self, count, indexes):
        self.count = count
        self.indexes = indexes

    def count_documents(self, query):
        assert query == {}
        return self.count

    def index_information(self):
        return {name: {} for name in self.indexes}


class FakeDatabase:
    name = "mip"
    client = FakeClient()

    def __init__(self, counts):
        self.collections = {
            name: FakeCollection(count, _index_names(name))
            for name, count in counts.items()
        }

    def list_collection_names(self):
        return list(self.collections)

    def __getitem__(self, name):
        return self.collections[name]


def test_load_expected_counts(tmp_path):
    path = tmp_path / "counts.json"
    path.write_text(json.dumps(EXPECTED_COUNTS), encoding="utf-8")

    assert load_expected_counts(path) == EXPECTED_COUNTS


def test_load_expected_counts_rejects_incomplete_contract(tmp_path):
    path = tmp_path / "counts.json"
    path.write_text(json.dumps({"products": 10}), encoding="utf-8")

    with pytest.raises(ValueError):
        load_expected_counts(path)


def test_health_report_is_healthy_for_matching_database():
    counts = EXPECTED_COUNTS

    report = run_health_checks(FakeDatabase(counts), counts)

    assert report.ok
    assert all(check.ok for check in report.checks)


def test_health_report_detects_bad_count_and_missing_index():
    expected = EXPECTED_COUNTS
    database = FakeDatabase({**expected, "products": 1})
    database.collections["workshifts"].indexes.remove("date_-1_shiftNumber_1")

    report = run_health_checks(database, expected)
    failures = {check.name for check in report.checks if not check.ok}

    assert not report.ok
    assert "count:products" in failures
    assert "indexes:workshifts" in failures
