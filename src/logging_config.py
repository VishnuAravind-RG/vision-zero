"""Shared logging setup.

The pipeline previously used bare `print()` calls, which made it impossible to
silence inference chatter or to raise verbosity when debugging a bad track.
Every module now logs through here instead.
"""

from __future__ import annotations

import logging
import sys

_CONFIGURED = False

_FORMAT = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"
_DATEFMT = "%H:%M:%S"


def configure_logging(level: str | int | None = None) -> None:
    """Install a single stderr handler on the root logger. Idempotent."""
    global _CONFIGURED

    if level is None:
        from config.settings import LOG_LEVEL

        level = LOG_LEVEL

    if isinstance(level, str):
        level = getattr(logging, level.strip().upper(), logging.INFO)

    root = logging.getLogger()

    if not _CONFIGURED:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(_FORMAT, datefmt=_DATEFMT))
        root.addHandler(handler)
        _CONFIGURED = True

    root.setLevel(level)

    # Ultralytics logs a banner per inference call at INFO; keep it quiet.
    logging.getLogger("ultralytics").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a module logger, configuring logging on first use."""
    if not _CONFIGURED:
        configure_logging()
    return logging.getLogger(name)
