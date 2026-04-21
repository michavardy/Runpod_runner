"""ssh / scp subprocess wrappers."""
from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from typing import List, Optional, Tuple

log = logging.getLogger(__name__)

# RunPod's sshd sometimes refuses new connections for a few seconds when
# many short-lived sessions are opened in quick succession (MaxStartups).
# We transparently retry a handful of times with gentle backoff.
_RETRIES = 7
_BACKOFF = (1.0, 2.0, 4.0, 8.0, 12.0, 16.0, 20.0)


def _is_transient_ssh_error(rc: int, stderr: str) -> bool:
    if rc in (255,):
        return True
    s = (stderr or "").lower()
    return any(
        needle in s
        for needle in (
            "connection closed",
            "connection reset",
            "connection refused",
            "connection timed out",
            "kex_exchange_identification",
            "broken pipe",
        )
    )


def _ssh_base(ssh_key: Path, port: int) -> List[str]:
    return [
        "ssh",
        "-i", str(ssh_key),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "IdentitiesOnly=yes",
        "-o", "LogLevel=ERROR",
        "-o", "ServerAliveInterval=30",
        "-p", str(port),
    ]


def _scp_base(ssh_key: Path, port: int) -> List[str]:
    return [
        "scp",
        "-i", str(ssh_key),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "IdentitiesOnly=yes",
        "-o", "LogLevel=ERROR",
        "-P", str(port),
        "-r",
    ]


def ssh_check(ssh_key: Path, ip: str, port: int, timeout_s: int = 20) -> bool:
    cmd = _ssh_base(ssh_key, port) + [
        "-o", "ConnectTimeout=10",
        "-o", "BatchMode=yes",
        f"root@{ip}", "echo ready",
    ]
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout_s,
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        log.debug("ssh_check %s:%d timed out after %ds", ip, port, timeout_s)
        return False
    if r.returncode == 0 and "ready" in r.stdout:
        return True
    # Helpful diagnostics: emit at WARNING so the CLI surfaces them.
    snippet = (r.stderr or r.stdout or "").strip().replace("\n", " | ")[:240]
    log.warning(
        "ssh_check %s:%d rc=%d %s", ip, port, r.returncode, snippet or "(no output)",
    )
    return False


def ssh_exec(
    ssh_key: Path, ip: str, port: int, command: str,
    *, stream_prefix: Optional[str] = None, check: bool = False,
) -> Tuple[int, str, str]:
    if stream_prefix is None:
        cmd = _ssh_base(ssh_key, port) + [f"root@{ip}", command]
        log.debug("ssh exec (capture): %s", command)
        for attempt in range(_RETRIES):
            r = subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
            if not _is_transient_ssh_error(r.returncode, r.stderr):
                break
            if attempt + 1 >= _RETRIES:
                break
            sleep_s = _BACKOFF[min(attempt, len(_BACKOFF) - 1)]
            log.warning(
                "ssh exec transient rc=%d (attempt %d/%d); retrying in %.1fs: %s",
                r.returncode, attempt + 1, _RETRIES, sleep_s,
                (r.stderr or "").strip().splitlines()[0:1],
            )
            time.sleep(sleep_s)
        if check and r.returncode != 0:
            raise RuntimeError(
                f"remote command failed (rc={r.returncode}): {r.stderr}"
            )
        return r.returncode, r.stdout, r.stderr

    cmd = _ssh_base(ssh_key, port) + ["-tt", f"root@{ip}", command]
    log.debug("ssh exec (stream): %s", command)
    stream_logger = logging.getLogger(f"remote.{stream_prefix}")
    for attempt in range(_RETRIES):
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1, encoding="utf-8", errors="replace",
        )
        assert proc.stdout is not None
        saw_output = False
        for line in proc.stdout:
            saw_output = True
            stream_logger.info(line.rstrip("\r\n"))
        proc.wait()
        if proc.returncode != 255 or saw_output or attempt + 1 >= _RETRIES:
            break
        sleep_s = _BACKOFF[min(attempt, len(_BACKOFF) - 1)]
        log.warning(
            "ssh stream transient rc=255 (attempt %d/%d); retrying in %.1fs",
            attempt + 1, _RETRIES, sleep_s,
        )
        time.sleep(sleep_s)
    if check and proc.returncode != 0:
        raise RuntimeError(f"remote command failed (rc={proc.returncode})")
    return proc.returncode, "", ""


def _scp_with_retry(cmd: list[str], label: str) -> subprocess.CompletedProcess:
    for attempt in range(_RETRIES):
        r = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        if r.returncode == 0 or not _is_transient_ssh_error(r.returncode, r.stderr):
            return r
        if attempt + 1 >= _RETRIES:
            return r
        sleep_s = _BACKOFF[min(attempt, len(_BACKOFF) - 1)]
        log.warning(
            "%s transient rc=%d (attempt %d/%d); retrying in %.1fs",
            label, r.returncode, attempt + 1, _RETRIES, sleep_s,
        )
        time.sleep(sleep_s)
    return r


def scp_upload(ssh_key: Path, ip: str, port: int, local: Path, remote: str) -> None:
    cmd = _scp_base(ssh_key, port) + [str(local), f"root@{ip}:{remote}"]
    log.debug("scp up: %s -> %s", local, remote)
    r = _scp_with_retry(cmd, f"scp up {local.name}")
    if r.returncode != 0:
        raise RuntimeError(f"scp upload failed: {r.stderr}")


def scp_download(ssh_key: Path, ip: str, port: int, remote: str, local: Path) -> None:
    local.parent.mkdir(parents=True, exist_ok=True)
    cmd = _scp_base(ssh_key, port) + [f"root@{ip}:{remote}", str(local)]
    log.debug("scp down: %s -> %s", remote, local)
    r = _scp_with_retry(cmd, f"scp down {Path(remote).name}")
    if r.returncode != 0:
        raise RuntimeError(f"scp download failed: {r.stderr}")
