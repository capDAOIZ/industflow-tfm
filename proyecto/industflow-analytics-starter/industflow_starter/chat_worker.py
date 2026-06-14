"""Persistent local worker for queued conversational runs."""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.database import Database

from .chat import ConversationalAgent, RUNS_COLLECTION
from .config import get_settings
from .db import require_analytics_write
from .operational_logging import event


ACTIVE_STATUSES = {"interpreting", "validating", "executing_tools", "explaining"}


class ChatWorker:
    def __init__(self, db: Database, poll_seconds: float = .5):
        require_analytics_write(db, "chat worker")
        self.db = db
        self.poll_seconds = poll_seconds
        self.worker_id = str(uuid4())
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.logger = logging.getLogger(__name__)

    def recover_stale(self, stale_after_seconds: int | None = None) -> dict[str, int]:
        settings = get_settings()
        threshold = datetime.now(timezone.utc) - timedelta(
            seconds=stale_after_seconds or settings.chat_lease_seconds
        )
        query = {
            "status": {"$in": sorted(ACTIVE_STATUSES)},
            "$or": [{"leaseExpiresAt": {"$lt": datetime.now(timezone.utc)}},
                    {"updatedAt": {"$lt": threshold}}],
        }
        recoverable = self.db[RUNS_COLLECTION].update_many(
            {**query, "attemptCount": {"$lt": settings.chat_max_attempts}},
            {"$set": {"status": "queued", "recoverable": True, "lastError": "worker lease expired"},
             "$unset": {"workerId": "", "claimedAt": "", "leaseExpiresAt": ""}},
        ).modified_count
        failed = self.db[RUNS_COLLECTION].update_many(
            {**query, "attemptCount": {"$gte": settings.chat_max_attempts}},
            {"$set": {"status": "failed", "recoverable": False,
                      "lastError": "maximum recovery attempts exceeded",
                      "completedAt": datetime.now(timezone.utc)}},
        ).modified_count
        if recoverable or failed:
            event(self.logger, "chat_runs_recovered", requeued=recoverable, failed=failed)
        return {"requeued": recoverable, "failed": failed}

    def claim_next(self) -> dict | None:
        now = datetime.now(timezone.utc)
        lease = now + timedelta(seconds=get_settings().chat_lease_seconds)
        return self.db[RUNS_COLLECTION].find_one_and_update(
            {"status": "queued", "$or": [
                {"attemptCount": {"$lt": get_settings().chat_max_attempts}},
                {"attemptCount": {"$exists": False}},
            ]},
            {"$set": {"status": "interpreting", "workerId": self.worker_id, "claimedAt": now,
                      "leaseExpiresAt": lease, "recoverable": True},
             "$inc": {"attemptCount": 1}},
            sort=[("createdAt", 1)],
            return_document=ReturnDocument.AFTER,
        )

    def run_once(self) -> bool:
        self.recover_stale()
        run = self.claim_next()
        if not run:
            return False
        event(self.logger, "chat_run_claimed", run_id=run["_id"], worker_id=self.worker_id)
        ConversationalAgent(self.db).process_run(run["_id"])
        return True

    def run_loop(self) -> None:
        while not self._stop.wait(self.poll_seconds):
            try:
                self.run_once()
            except Exception as exc:
                self.logger.exception("chat_worker_error error=%s", exc)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self.run_loop, name="mip-chat-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
