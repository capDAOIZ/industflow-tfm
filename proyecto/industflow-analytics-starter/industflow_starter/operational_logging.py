"""Small, dependency-free operational logging helpers."""
from __future__ import annotations

import logging
from typing import Any

from .config import get_settings


def configure_logging() -> None:
    logging.basicConfig(
        level=getattr(logging, get_settings().log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def event(logger: logging.Logger, name: str, **fields: Any) -> None:
    safe = " ".join(f"{key}={value}" for key, value in sorted(fields.items()))
    logger.info("%s %s", name, safe)
