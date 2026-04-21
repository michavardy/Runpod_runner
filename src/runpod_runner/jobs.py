"""RunSpec / RunResult dataclasses."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


DEFAULT_ENV_BLOCKLIST: Tuple[str, ...] = (
    "PATH", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOMEPATH", "HOMEDRIVE",
    "VIRTUAL_ENV", "CONDA_", "SSH_", "TERM", "SHELL", "PWD", "OLDPWD",
    "COMSPEC", "SYSTEMROOT", "WINDIR", "PROGRAMFILES", "PROGRAMDATA",
)


@dataclass
class RunSpec:
    cmd: str
    name: Optional[str] = None
    workdir: str = "/workspace/job"
    requirements: Optional[Path] = None
    modules: List[Path] = field(default_factory=list)
    startup_script: Optional[Path] = None
    uploads: List[Tuple[Path, str]] = field(default_factory=list)
    pulls: List[Tuple[str, Path]] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    forward_env: List[str] = field(default_factory=list)
    env_blocklist: Tuple[str, ...] = DEFAULT_ENV_BLOCKLIST
    timeout_ready_s: int = 600
    budget_usd: Optional[float] = None
    keep_alive: bool = False
    artifacts_dir: Path = Path("artifacts")
    experiment_id: Optional[str] = None  # for directory grouping
    gpu_type_override: Optional[str] = None
    image_override: Optional[str] = None
    metadata: Dict[str, object] = field(default_factory=dict)


@dataclass
class RunResult:
    name: str
    pod_id: Optional[str]
    exit_code: Optional[int]
    status: str
    error: Optional[str]
    duration_s: float
    run_dir: Path
    total_cost_usd: float = 0.0
