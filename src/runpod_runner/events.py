"""Typed events published on the runner's event bus."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class RunEvent:
    run_num: int
    run_id: str
    ts: float = field(default_factory=time.time)

    @property
    def kind(self) -> str:
        return type(self).__name__

    def to_dict(self) -> dict:
        d = asdict(self)
        d["kind"] = self.kind
        return d


@dataclass
class StatusChange(RunEvent):
    status: str = ""


@dataclass
class PodCreated(RunEvent):
    pod_id: str = ""
    gpu_type: str = ""
    ip: Optional[str] = None
    ssh_port: Optional[int] = None


@dataclass
class LogLine(RunEvent):
    source: str = "driver"   # driver | stdout | stderr | system
    level: str = "INFO"
    text: str = ""


@dataclass
class Metrics(RunEvent):
    cpu_pct: float = 0.0
    # Per-device sparkline data: each entry [util_pct, mem_pct]
    gpus: list = field(default_factory=list)  # list[dict(util_pct, mem_pct, name)]
    ram_pct: float = 0.0
    cost_usd: float = 0.0
    cost_per_hr: float = 0.0


@dataclass
class Finished(RunEvent):
    exit_code: int = -1
    status: str = "error"
    error: Optional[str] = None
    duration_s: float = 0.0
    total_cost_usd: float = 0.0


@dataclass
class ExperimentMeta(RunEvent):
    """Broadcast once at startup so the UI can render the metadata panel."""
    run_num: int = 0
    run_id: str = ""
    experiment_id: str = ""
    image: str = ""
    total_runs: int = 0
    account_balance_usd: Optional[float] = None
    console_url: str = "https://www.runpod.io/console/pods"
