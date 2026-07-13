"""Structured logging setup.

One place configures logging for the whole process: a console handler and a
dated file handler, both UTF-8, at the level from :class:`LoggingConfig`. Every
module obtains its logger via :func:`get_logger` so log lines carry the emitting
module's name.

This replaces V1's ad-hoc setup and, together with the Event Bus's error policy,
ensures failures are *visible* rather than swallowed.
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.core.config import LoggingConfig

_LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Guard so repeated calls (e.g. tests, re-entry) don't stack handlers.
_configured = False


def setup_logging(config: LoggingConfig, *, force: bool = False) -> None:
    """Configure the root logger from ``config``. Idempotent unless ``force``.

    Parameters
    ----------
    config:
        Logging settings (level, directory, console/file toggles).
    force:
        Reconfigure even if already configured (drops existing handlers first).
        Useful in tests.
    """
    global _configured
    if _configured and not force:
        return

    root = logging.getLogger()
    root.setLevel(_resolve_level(config.level))

    # Remove any handlers we (or a previous call) installed.
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    if config.to_console:
        console = logging.StreamHandler(stream=sys.stdout)
        console.setFormatter(formatter)
        root.addHandler(console)

    if config.to_file:
        log_dir = Path(config.log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
        # Dated filename keeps one file per day; rotation caps a single day's
        # size so a runaway loop can't fill the disk.
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
        log_path = log_dir / f"wakie_{stamp}.log"
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    _configured = True
    logging.getLogger(__name__).debug(
        "logging configured: level=%s console=%s file=%s",
        config.level,
        config.to_console,
        config.to_file,
    )


def _resolve_level(level: str) -> int:
    """Map a level name to its numeric value, defaulting to INFO."""
    resolved = logging.getLevelName(level.upper())
    return resolved if isinstance(resolved, int) else logging.INFO


def get_logger(name: str) -> logging.Logger:
    """Return a module logger. Use ``get_logger(__name__)`` everywhere."""
    return logging.getLogger(name)
