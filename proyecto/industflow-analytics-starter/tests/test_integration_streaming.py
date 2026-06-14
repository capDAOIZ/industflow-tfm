from datetime import datetime, timezone
from pathlib import Path

import pytest

from industflow_starter.db import get_db
from industflow_starter.streaming import IncrementalIngestor


pytestmark = pytest.mark.integration


def _event(sequence: int, station_id: str) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "source": "integration",
        "partition": "stations",
        "sequence": sequence,
        "collection": "stations",
        "operation": "upsert",
        "document": {
            "_id": station_id,
            "name": station_id,
            "deleted": False,
            "createdAt": now,
            "modifiedAt": now,
        },
        "occurred_at": now,
    }


def _workshift_event() -> dict:
    now = datetime.now(timezone.utc)
    return {
        "source": "integration",
        "partition": "workshifts",
        "sequence": 1,
        "collection": "workshifts",
        "operation": "upsert",
        "document": {
            "_id": "workshift-1",
            "deleted": False,
            "startedAt": now,
            "modifiedAt": now,
            "created": 0,
            "finished": 0,
            "expectedCreatingOutput": 1,
            "expectedPackingOutput": 1,
            "downtimes": [],
        },
        "occurred_at": now,
    }


def test_incremental_ingestion_is_idempotent_and_recovers_sequence_gaps():
    main_db = get_db()
    db_name = "mip_demo_stream_integration_test"
    main_db.client.drop_database(db_name)
    db = main_db.client[db_name]
    ingestor = IncrementalIngestor(db)
    try:
        first = ingestor.process([_event(1, "station-1")], trigger_observer=False)
        duplicate = ingestor.process([_event(1, "station-1")], trigger_observer=False)
        gap = ingestor.process([_event(3, "station-3")], trigger_observer=False)
        second = ingestor.process([_event(2, "station-2")], trigger_observer=False)
        recovered = ingestor.retry(trigger_observer=False)

        assert first.applied == 1
        assert duplicate.duplicates == 1
        assert gap.deferred == 1
        assert second.applied == 1
        assert recovered.applied == 1
        assert db["stations"].count_documents({}) == 3
        status = ingestor.status()
        assert status["pendingEvents"] == 0
        assert status["checkpoints"][0]["sequence"] == 3
    finally:
        main_db.client.drop_database(db_name)


def test_incremental_event_activates_observer_after_application():
    main_db = get_db()
    db_name = "mip_demo_stream_observer_integration_test"
    main_db.client.drop_database(db_name)
    db = main_db.client[db_name]
    ingestor = IncrementalIngestor(db)
    try:
        result = ingestor.process([_workshift_event()], trigger_observer=True)

        assert result.applied == 1
        assert result.observer_status == "completed"
        assert db["_mip_observer_runs"].count_documents({"status": "completed"}) == 1
    finally:
        main_db.client.drop_database(db_name)


def test_observer_failure_is_recorded_without_losing_applied_event():
    main_db = get_db()
    db_name = "mip_demo_stream_observer_failure_test"
    main_db.client.drop_database(db_name)
    db = main_db.client[db_name]
    ingestor = IncrementalIngestor(db)
    try:
        result = ingestor.process([_event(1, "station-1")], trigger_observer=True)

        assert result.applied == 1
        assert result.failed == 1
        assert result.status == "completed_with_errors"
        assert result.observer_status == "failed"
        run = db["_mip_stream_runs"].find_one({"_id": result.run_id})
        assert run["observerError"] == "No production data available for observation"
    finally:
        main_db.client.drop_database(db_name)


def test_failed_event_stops_automatic_retries_after_dead_letter(monkeypatch):
    main_db = get_db()
    db_name = "mip_demo_stream_dead_letter_test"
    main_db.client.drop_database(db_name)
    db = main_db.client[db_name]
    ingestor = IncrementalIngestor(db)
    monkeypatch.setattr(
        ingestor,
        "_apply",
        lambda event: (_ for _ in ()).throw(RuntimeError("simulated failure")),
    )
    try:
        ingestor.process([_event(1, "station-1")], trigger_observer=False)
        ingestor.retry(trigger_observer=False)
        third = ingestor.retry(trigger_observer=False)
        exhausted = ingestor.retry(trigger_observer=False)

        assert third.failed == 1
        assert exhausted.received == 0
        assert db["_mip_stream_events"].find_one({})["status"] == "dead_lettered"
        assert db["_mip_stream_dead_letters"].count_documents({}) == 1
    finally:
        main_db.client.drop_database(db_name)


def test_directory_loop_quarantines_malformed_batch_and_continues(tmp_path: Path):
    main_db = get_db()
    db_name = "mip_demo_stream_directory_failure_test"
    main_db.client.drop_database(db_name)
    db = main_db.client[db_name]
    ingestor = IncrementalIngestor(db)
    malformed = tmp_path / "malformed.jsonl"
    malformed.write_text("{invalid-json", encoding="utf-8")
    try:
        results = ingestor.run_directory_loop(tmp_path, max_cycles=1)

        assert results[0].failed == 1
        assert not malformed.exists()
        assert (tmp_path / "failed" / malformed.name).exists()
        assert db["_mip_stream_dead_letters"].count_documents({}) == 1
    finally:
        main_db.client.drop_database(db_name)
