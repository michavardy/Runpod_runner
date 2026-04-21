"""Logging setup for the driver.

The web UI gets richer telemetry via the event bus; the CLI just uses stdlib
logging with a compact format.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional


def setup_logging(
    *,
    verbosity: int = 1,
    log_file: Optional[Path] = None,
    console: bool = True,
    quiet: bool = False,
) -> None:
    level = logging.WARNING
    if verbosity == 1:
        level = logging.INFO
    elif verbosity >= 2:
        level = logging.DEBUG

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    for h in list(root.handlers):
        root.removeHandler(h)

    if console and not quiet:
        ch = logging.StreamHandler(sys.stderr)
        ch.setLevel(level)
        ch.setFormatter(
            logging.Formatter("%(asctime)s  %(levelname)-5s  %(name)s | %(message)s",
                              datefmt="%H:%M:%S")
        )
        root.addHandler(ch)

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(log_file, encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s | %(message)s")
        )
        root.addHandler(fh)

    # Silence noisy third-party libs
    for name in ("urllib3", "paramiko", "httpx", "httpcore", "asyncio", "websockets"):
        logging.getLogger(name).setLevel(logging.WARNING)
