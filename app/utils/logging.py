"""Application logging configuration."""

from __future__ import annotations

import logging
import os


def configure_logging() -> None:
    level_name = "DEBUG" if _debug_enabled() else os.getenv("TRENDLY_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _debug_enabled() -> bool:
    return os.getenv("TRENDLY_DEBUG", "").strip().lower() in ("1", "true", "yes")
