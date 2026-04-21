"""Configuration: loads `.env`, exposes `RunPodConfig`."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


DEFAULT_IMAGE = "runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04"
DEFAULT_GPU_TYPE = "NVIDIA GeForce RTX 4090"


@dataclass
class RunPodConfig:
    api_key: str
    gpu_type: str = DEFAULT_GPU_TYPE
    image: str = DEFAULT_IMAGE
    volume_gb: int = 20
    container_disk_gb: int = 10
    cloud_type: str = "SECURE"
    ssh_key: Path = field(default_factory=lambda: Path.home() / ".ssh" / "runpod")

    def redacted(self) -> dict:
        return {
            "api_key": f"{self.api_key[:4]}…" if self.api_key else "",
            "gpu_type": self.gpu_type,
            "image": self.image,
            "volume_gb": self.volume_gb,
            "container_disk_gb": self.container_disk_gb,
            "cloud_type": self.cloud_type,
            "ssh_key": str(self.ssh_key),
        }


def load_config(
    *,
    gpu_type: Optional[str] = None,
    image: Optional[str] = None,
    ssh_key: Optional[Path] = None,
    dotenv_path: Optional[Path] = None,
) -> RunPodConfig:
    """Load configuration from the nearest `.env` and process environment.

    Explicit kwargs win over env vars.
    """
    env_path = dotenv_path if dotenv_path is not None else (Path.cwd() / ".env")
    if env_path.exists():
        load_dotenv(env_path, override=False)

    api_key = os.environ.get("RUNPOD_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "RUNPOD_API_KEY is not set. Put it in .env or export it."
        )

    resolved_key = ssh_key
    if resolved_key is None:
        raw = os.environ.get("RUNPOD_SSH_KEY", str(Path.home() / ".ssh" / "runpod"))
        resolved_key = Path(os.path.expanduser(raw)).expanduser()
    else:
        resolved_key = Path(os.path.expanduser(str(resolved_key))).expanduser()

    if not resolved_key.exists():
        raise RuntimeError(
            f"SSH key not found at {resolved_key}. "
            "Set RUNPOD_SSH_KEY in .env or pass --ssh-key."
        )

    return RunPodConfig(
        api_key=api_key,
        gpu_type=gpu_type or os.environ.get("RUNPOD_GPU_TYPE", DEFAULT_GPU_TYPE),
        image=image or os.environ.get("RUNPOD_IMAGE", DEFAULT_IMAGE),
        volume_gb=int(os.environ.get("RUNPOD_VOLUME_SIZE", "20")),
        container_disk_gb=int(os.environ.get("RUNPOD_CONTAINER_DISK", "10")),
        cloud_type=os.environ.get("RUNPOD_CLOUD_TYPE", "SECURE"),
        ssh_key=resolved_key,
    )
