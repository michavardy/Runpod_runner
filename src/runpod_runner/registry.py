"""Process-global registry of live runs, keyed by run_num.

Used by the web UI to address runs for actions (kill/escalate/etc.) and
to expose pod-side stdout/stderr locations.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


@dataclass
class RunHandle:
    run_num: int
    run_id: str
    name: str
    experiment_id: str
    gpu_type: str = ""
    pod_id: Optional[str] = None
    ip: Optional[str] = None
    ssh_port: Optional[int] = None
    status: str = "pending"
    log_file: Optional[Path] = None
    pod_stdout_remote: Optional[str] = None
    pod_stderr_remote: Optional[str] = None
    pod_stdout_local: Optional[Path] = None
    pod_stderr_local: Optional[Path] = None

    def to_dict(self) -> dict:
        return {
            "run_num": self.run_num,
            "run_id": self.run_id,
            "name": self.name,
            "experiment_id": self.experiment_id,
            "gpu_type": self.gpu_type,
            "pod_id": self.pod_id,
            "ip": self.ip,
            "ssh_port": self.ssh_port,
            "status": self.status,
            "log_file": str(self.log_file) if self.log_file else None,
            "pod_stdout_local": str(self.pod_stdout_local) if self.pod_stdout_local else None,
            "pod_stderr_local": str(self.pod_stderr_local) if self.pod_stderr_local else None,
        }


_lock = threading.Lock()
_handles: Dict[int, RunHandle] = {}


def register(handle: RunHandle) -> None:
    with _lock:
        _handles[handle.run_num] = handle


def update(run_num: int, **fields) -> None:
    with _lock:
        h = _handles.get(run_num)
        if h is None:
            return
        for k, v in fields.items():
            setattr(h, k, v)


def get(run_num: int) -> Optional[RunHandle]:
    with _lock:
        return _handles.get(run_num)


def all_handles() -> list[RunHandle]:
    with _lock:
        return list(_handles.values())


def clear() -> None:
    with _lock:
        _handles.clear()
