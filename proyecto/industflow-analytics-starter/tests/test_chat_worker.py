from datetime import datetime, timedelta, timezone

from industflow_starter.chat import RUNS_COLLECTION
from industflow_starter.chat_worker import ChatWorker
from industflow_starter.db import get_db


def test_worker_recovers_expired_lease():
    db = get_db()
    now = datetime.now(timezone.utc)
    db[RUNS_COLLECTION].replace_one({"_id": "stale-worker-run"}, {
        "_id": "stale-worker-run", "status": "interpreting", "attemptCount": 1,
        "leaseExpiresAt": now - timedelta(seconds=1), "updatedAt": now,
    }, upsert=True)
    result = ChatWorker(db).recover_stale()
    assert result["requeued"] == 1
    assert db[RUNS_COLLECTION].find_one({"_id": "stale-worker-run"})["status"] == "queued"
    db[RUNS_COLLECTION].delete_one({"_id": "stale-worker-run"})
