"""Infrastructure health checks for a reproducible imported data slice."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pymongo.database import Database
from pymongo.errors import PyMongoError

from .config import get_settings
from .db import COLLECTIONS, get_db
from .importer import INDEX_PLAN


MIN_MONGO_MAJOR = 7


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


@dataclass(frozen=True)
class HealthReport:
    ok: bool
    checks: list[CheckResult]

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "checks": [asdict(check) for check in self.checks]}


def load_expected_counts(path: Path) -> dict[str, int]:
    """Load frozen collection counts from JSON."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not all(
        isinstance(name, str) and isinstance(count, int)
        for name, count in raw.items()
    ):
        raise ValueError(f"Expected a JSON object of integer counts in {path}")
    required = {name.removeprefix("platform.") for name in COLLECTIONS}
    if set(raw) != required:
        missing = sorted(required - set(raw))
        extra = sorted(set(raw) - required)
        raise ValueError(
            f"Expected counts must match required collections; missing={missing}, extra={extra}"
        )
    return raw


def _required_index_names() -> dict[str, set[str]]:
    return {
        collection: {
            "_".join(f"{field}_{direction}" for field, direction in keys)
            for keys in plans
        }
        for collection, plans in INDEX_PLAN.items()
    }


def run_health_checks(
    db: Database,
    expected_counts: dict[str, int],
) -> HealthReport:
    """Check MongoDB version, collections, exact counts, and required indexes."""
    checks: list[CheckResult] = []

    try:
        ping = db.client.admin.command("ping").get("ok") == 1
        checks.append(CheckResult("mongodb_connection", ping, f"database={db.name}"))
        version = str(db.client.server_info()["version"])
        major = int(version.split(".", 1)[0])
        checks.append(
            CheckResult(
                "mongodb_version",
                major >= MIN_MONGO_MAJOR,
                f"version={version}; required>={MIN_MONGO_MAJOR}",
            )
        )
    except (PyMongoError, ValueError, KeyError) as exc:
        checks.append(CheckResult("mongodb_connection", False, str(exc)))
        return HealthReport(False, checks)

    actual_collections = set(db.list_collection_names())
    required_collections = {
        name.removeprefix("platform.") for name in COLLECTIONS
    }
    missing_collections = sorted(required_collections - actual_collections)
    checks.append(
        CheckResult(
            "required_collections",
            not missing_collections,
            "all present" if not missing_collections else f"missing={missing_collections}",
        )
    )

    for name, expected in sorted(expected_counts.items()):
        actual = db[name].count_documents({})
        checks.append(
            CheckResult(
                f"count:{name}",
                actual == expected,
                f"actual={actual}; expected={expected}",
            )
        )

    for name, required in sorted(_required_index_names().items()):
        actual = set(db[name].index_information())
        missing = sorted(required - actual)
        checks.append(
            CheckResult(
                f"indexes:{name}",
                not missing,
                "all present" if not missing else f"missing={missing}",
            )
        )

    return HealthReport(all(check.ok for check in checks), checks)


def run_configured_health_checks(
    uri: str | None = None,
    expected_counts_path: Path | None = None,
) -> HealthReport:
    """Run health checks using configured connection and frozen counts."""
    settings = get_settings()
    counts_path = expected_counts_path or settings.expected_counts_path
    expected_counts = load_expected_counts(counts_path)
    return run_health_checks(get_db(uri), expected_counts)
