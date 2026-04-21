"""Concurrent batch runner."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable, List, Optional

from .config import RunPodConfig, load_config
from .events import RunEvent
from .jobs import RunResult, RunSpec
from .runner import run as run_one

log = logging.getLogger(__name__)

EventSink = Callable[[RunEvent], None]


def run_batch(
    specs: List[RunSpec],
    *,
    config: Optional[RunPodConfig] = None,
    max_concurrency: int = 4,
    on_event: Optional[EventSink] = None,
    start_num: int = 1,
) -> List[RunResult]:
    """Launch every spec concurrently, bounded by a semaphore."""
    cfg = config or load_config()
    results: dict[int, RunResult] = {}
    sem = threading.Semaphore(max_concurrency)
    threads: list[threading.Thread] = []

    def worker(idx: int, spec: RunSpec) -> None:
        with sem:
            try:
                res = run_one(spec, config=cfg, on_event=on_event, run_num=idx)
            except Exception as e:  # pragma: no cover
                log.exception("run_num=%d crashed: %s", idx, e)
                return
            results[idx] = res

    for offset, spec in enumerate(specs):
        t = threading.Thread(
            target=worker, args=(start_num + offset, spec),
            name=f"run-{start_num + offset}", daemon=False,
        )
        t.start()
        threads.append(t)

    for t in threads:
        t.join()
    return [results[i] for i in sorted(results.keys())]
