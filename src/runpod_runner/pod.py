"""RunPod SDK wrapper: create pod, poll for RUNNING, get ssh endpoint, terminate."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional

import runpod

from .config import RunPodConfig

log = logging.getLogger(__name__)


@dataclass
class PodConnection:
    pod_id: str
    ip: str
    ssh_port: int
    gpu_type: str


_SDK_INITED = False


def init_sdk(cfg: RunPodConfig) -> None:
    global _SDK_INITED
    runpod.api_key = cfg.api_key
    _SDK_INITED = True


def create_pod(cfg: RunPodConfig, name: str) -> str:
    pod = runpod.create_pod(
        name=name,
        image_name=cfg.image,
        gpu_type_id=cfg.gpu_type,
        cloud_type=cfg.cloud_type,
        volume_in_gb=cfg.volume_gb,
        container_disk_in_gb=cfg.container_disk_gb,
        start_ssh=True,
        ports="22/tcp",
    )
    pod_id = pod["id"] if isinstance(pod, dict) else pod
    log.info("created pod %s (name=%s)", pod_id, name)
    return pod_id


def _pod_info(pod_id: str) -> dict:
    try:
        return runpod.get_pod(pod_id) or {}
    except Exception as e:
        log.debug("get_pod(%s) failed: %s", pod_id, e)
        return {}


def get_ssh_target(pod_id: str) -> Optional[tuple[str, int]]:
    info = _pod_info(pod_id)
    runtime = info.get("runtime") or {}
    for port in runtime.get("ports", []) or []:
        if port.get("privatePort") == 22:
            return port["ip"], int(port["publicPort"])
    return None


def get_cost_per_hr(pod_id: str) -> float:
    info = _pod_info(pod_id)
    try:
        return float(info.get("costPerHr", 0.0) or 0.0)
    except Exception:
        return 0.0


def wait_for_running(pod_id: str, timeout_s: int = 600) -> tuple[str, int]:
    t0 = time.time()
    last_status = None
    while time.time() - t0 < timeout_s:
        info = _pod_info(pod_id)
        status = info.get("desiredStatus") or info.get("status")
        if status != last_status:
            log.info("pod %s status=%s", pod_id, status)
            last_status = status
        target = get_ssh_target(pod_id)
        if target is not None:
            return target
        time.sleep(5)
    raise TimeoutError(f"pod {pod_id} did not expose ssh within {timeout_s}s")


def terminate_pod(pod_id: str) -> None:
    try:
        runpod.terminate_pod(pod_id)
        log.info("terminated pod %s", pod_id)
    except Exception as e:
        log.warning("terminate_pod(%s) failed: %s", pod_id, e)


def get_account_balance() -> Optional[float]:
    """Return the user's current RunPod balance in USD, or None if unavailable."""
    try:
        user = runpod.get_user() or {}
        bal = user.get("currentSpendPerHr")  # placeholder — SDK shape varies
        credit = user.get("clientBalance")
        if credit is not None:
            return float(credit)
        if bal is not None:
            return float(bal)
    except Exception as e:
        log.debug("get_account_balance failed: %s", e)
    return None


def connect(cfg: RunPodConfig, *, name: str, timeout_s: int = 600) -> PodConnection:
    init_sdk(cfg)
    pod_id = create_pod(cfg, name)
    ip, port = wait_for_running(pod_id, timeout_s=timeout_s)
    return PodConnection(pod_id=pod_id, ip=ip, ssh_port=port, gpu_type=cfg.gpu_type)
