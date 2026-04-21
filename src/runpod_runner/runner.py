"""Runner: end-to-end lifecycle for one RunSpec."""
from __future__ import annotations

import json
import logging
import random
import string
import tempfile
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from . import packaging, pod as pod_mod, registry, ssh
from .config import RunPodConfig, load_config
from .env_forward import build_env_exports
from .events import Finished, LogLine, Metrics, PodCreated, RunEvent, StatusChange
from .jobs import RunResult, RunSpec

log = logging.getLogger(__name__)

EventSink = Callable[[RunEvent], None]


def _auto_name() -> str:
    return f"job-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


_RUN_ID_ALPHABET = string.ascii_letters + string.digits


def _gen_run_id() -> str:
    """Random 5-char alphanumeric (upper/lower/digits) run identifier."""
    return "".join(random.choices(_RUN_ID_ALPHABET, k=5))


def _wait_for_ssh(cfg: RunPodConfig, ip: str, port: int, timeout_s: int = 180) -> None:
    log.info("waiting for sshd on %s:%d (timeout=%ds)", ip, port, timeout_s)
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if ssh.ssh_check(cfg.ssh_key, ip, port):
            log.info("ssh online after %.0fs", time.time() - t0)
            return
        time.sleep(5)
    raise TimeoutError(f"sshd not answering on {ip}:{port} within {timeout_s}s")


def _prepare_bundle(spec: RunSpec, tmpdir: Path) -> Tuple[Path, bool]:
    bundle_dir = tmpdir / "bundle"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    reqs = packaging.build_combined_requirements(
        bundle_dir / "requirements.txt", spec.requirements, spec.modules,
    )
    has_wheelhouse = False
    if reqs.read_text(encoding="utf-8").strip():
        try:
            packaging.build_wheelhouse(
                reqs, bundle_dir / "wheelhouse",
                platform="manylinux_2_28_x86_64", python_version="310",
            )
            has_wheelhouse = True
        except Exception as e:
            log.warning("wheelhouse build failed (%s); will try online install", e)
    if spec.startup_script is not None:
        if not spec.startup_script.exists():
            raise FileNotFoundError(spec.startup_script)
        # Normalize line endings: Windows-authored scripts commonly use
        # CRLF, which breaks bash (e.g. ``set: pipefail\r: invalid option``).
        raw = spec.startup_script.read_bytes().replace(b"\r\n", b"\n")
        (bundle_dir / "startup.sh").write_bytes(raw)
    for mod in spec.modules:
        if not mod.exists():
            raise FileNotFoundError(mod)
        dest = bundle_dir / mod.name
        if mod.is_dir():
            import shutil
            shutil.copytree(mod, dest, dirs_exist_ok=True)
        else:
            dest.write_bytes(mod.read_bytes())
    tar = tmpdir / "bundle.tar.gz"
    packaging.tar_directory(bundle_dir, tar, exclude=("__pycache__", "*.pyc"))
    return tar, has_wheelhouse


def _upload_bundle(cfg: RunPodConfig, ip: str, port: int, tarball: Path, workdir: str) -> None:
    ssh.ssh_exec(cfg.ssh_key, ip, port, f"mkdir -p {workdir}", check=True)
    remote_tar = f"{workdir}/bundle.tar.gz"
    ssh.scp_upload(cfg.ssh_key, ip, port, tarball, remote_tar)
    ssh.ssh_exec(
        cfg.ssh_key, ip, port,
        f"cd {workdir} && tar -xzf bundle.tar.gz && rm bundle.tar.gz",
        check=True,
    )


def _upload_extras(cfg: RunPodConfig, ip: str, port: int, uploads: List[Tuple[Path, str]]) -> None:
    if not uploads:
        return
    parents: list[str] = []
    seen: set[str] = set()
    for _, remote in uploads:
        parent = remote.rsplit("/", 1)[0] or "/"
        if parent not in seen:
            seen.add(parent)
            parents.append(parent)
    # Single ssh call to create every parent directory, minimising sshd load.
    ssh.ssh_exec(
        cfg.ssh_key, ip, port,
        "mkdir -p " + " ".join(parents), check=True,
    )
    for local, remote in uploads:
        local = Path(local)
        if not local.exists():
            raise FileNotFoundError(f"upload source does not exist: {local}")
        ssh.scp_upload(cfg.ssh_key, ip, port, local, remote)


def _install_deps(cfg: RunPodConfig, ip: str, port: int, workdir: str, has_wheelhouse: bool) -> None:
    bundle = f"{workdir}/bundle"
    reqs_path = f"{bundle}/requirements.txt"
    # Skip pip entirely if there are no requirements.
    rc, stdout, _ = ssh.ssh_exec(
        cfg.ssh_key, ip, port,
        f"test -s {reqs_path} && wc -l < {reqs_path} || echo 0",
    )
    try:
        nlines = int((stdout.strip().splitlines() or ["0"])[-1])
    except ValueError:
        nlines = 0
    if nlines == 0:
        log.info("no requirements to install; skipping pip")
        return
    if has_wheelhouse:
        install = (
            f"pip install --quiet --no-index "
            f"--find-links {bundle}/wheelhouse "
            f"-r {reqs_path}"
        )
    else:
        install = f"pip install --quiet -r {reqs_path}"
    log.info("installing %d requirement(s) (wheelhouse=%s)", nlines, has_wheelhouse)
    rc, _, _ = ssh.ssh_exec(cfg.ssh_key, ip, port, install, stream_prefix="pip")
    if rc != 0:
        raise RuntimeError(f"dependency install failed (rc={rc})")


def _run_startup(cfg: RunPodConfig, ip: str, port: int, workdir: str) -> None:
    script = f"{workdir}/bundle/startup.sh"
    rc, _, _ = ssh.ssh_exec(cfg.ssh_key, ip, port, f"test -f {script}")
    if rc != 0:
        return
    ssh.ssh_exec(
        cfg.ssh_key, ip, port,
        f"chmod +x {script} && bash {script}",
        stream_prefix="startup", check=True,
    )


def _run_main(
    cfg: RunPodConfig, ip: str, port: int, spec: RunSpec,
    *, remote_stdout: str, remote_stderr: str,
) -> int:
    env_exports, n_env = build_env_exports(spec.forward_env, spec.env, spec.env_blocklist)
    preamble = (
        f"export PYTHONPATH={spec.workdir}/bundle:${{PYTHONPATH:-}} && "
        "export PYTHONUNBUFFERED=1 && "
        "export PYTHONIOENCODING=utf-8 && "
        "export LC_ALL=C.UTF-8 && export LANG=C.UTF-8"
    )
    if env_exports:
        preamble = f"{preamble} && {env_exports}"
    log_dir = remote_stdout.rsplit("/", 1)[0]
    full = (
        f"mkdir -p {log_dir} && "
        f"cd {spec.workdir} && {preamble} && "
        f"{{ {spec.cmd} ; }} "
        f"> >(tee {remote_stdout}) 2> >(tee {remote_stderr} >&2)"
    )
    log.info("running job cmd (%d forwarded env vars): %s", n_env, spec.cmd)
    rc, _, _ = ssh.ssh_exec(cfg.ssh_key, ip, port, full, stream_prefix="job")
    log.info("job command exited with rc=%s", rc)
    return rc


def _fetch_all(
    cfg: RunPodConfig, ip: str, port: int,
    *,
    pod_stdout: Tuple[str, Path],
    pod_stderr: Tuple[str, Path],
    pulls: List[Tuple[str, Path]],
    scratch_dir: Path,
) -> None:
    """Fetch pod_stdout.log + pod_stderr.log + every ``pulls`` entry using a
    single tarball round-trip. Minimises sshd load (RunPod's sshd occasionally
    rate-limits bursts of new connections)."""
    import tarfile

    entries: list[tuple[str, Path]] = [pod_stdout, pod_stderr] + list(pulls)
    if not entries:
        return

    # Build a tar-command that packages every entry under a shared prefix by
    # its absolute parent directory. ``tar -C <parent> <base>`` avoids storing
    # leading slashes (which tar strips anyway) and groups entries logically.
    remote_tar = f"/tmp/fetch_{uuid.uuid4().hex[:8]}.tar.gz"
    index: list[tuple[str, str, Path]] = []  # (parent, base, local)
    for remote, local in entries:
        remote = remote.rstrip("/")
        parent = remote.rsplit("/", 1)[0] or "/"
        base = remote.rsplit("/", 1)[-1]
        index.append((parent, base, Path(local)))

    parts = [f"cd {p} && tar -rf {remote_tar[:-3]} {b} 2>/dev/null || true"
             for p, b, _ in index]
    tar_cmd = (
        f"rm -f {remote_tar} {remote_tar[:-3]} && "
        + " && ".join(parts)
        + f" && gzip {remote_tar[:-3]}"
    )
    log.info("fetching %d files via single tarball %s", len(index), remote_tar)
    rc, _, err = ssh.ssh_exec(cfg.ssh_key, ip, port, tar_cmd)
    if rc != 0:
        msg = f"remote tar failed rc={rc}: {(err or '').strip()[:200]}"
        if pulls:
            raise RuntimeError(msg)
        log.warning(msg)
        return

    local_tar = scratch_dir / f"fetch_{uuid.uuid4().hex[:8]}.tar.gz"
    try:
        ssh.scp_download(cfg.ssh_key, ip, port, remote_tar, local_tar)
    except Exception as e:
        log.warning("scp fetch tarball failed: %s", e)
        ssh.ssh_exec(cfg.ssh_key, ip, port, f"rm -f {remote_tar}")
        return

    if not local_tar.exists() or local_tar.stat().st_size == 0:
        log.warning("fetch tarball empty or missing at %s", local_tar)
        return

    extract_dir = scratch_dir / f"fetch_extract_{uuid.uuid4().hex[:8]}"
    extract_dir.mkdir()
    try:
        with tarfile.open(local_tar, "r:gz") as tar:
            tar.extractall(extract_dir)
        # Move each extracted entry to its requested local path.
        for _parent, base, local in index:
            src = extract_dir / base
            if not src.exists():
                log.warning("expected %s missing in fetch tarball", base)
                continue
            local.parent.mkdir(parents=True, exist_ok=True)
            if local.exists():
                if local.is_dir():
                    import shutil
                    shutil.rmtree(local)
                else:
                    local.unlink()
            src.rename(local)
    finally:
        if local_tar.exists():
            local_tar.unlink()
        import shutil
        shutil.rmtree(extract_dir, ignore_errors=True)
        ssh.ssh_exec(cfg.ssh_key, ip, port, f"rm -f {remote_tar}")


def _download_pulls(cfg: RunPodConfig, ip: str, port: int,
                    pulls: List[Tuple[str, Path]]) -> None:
    """Legacy single-pull-per-tar fallback. Prefer ``_fetch_all``."""
    import tarfile
    for remote, local in pulls:
        local = Path(local)
        remote_tar = f"/tmp/pull_{uuid.uuid4().hex[:8]}.tar.gz"
        parent = remote.rstrip("/").rsplit("/", 1)[0] or "/"
        base = remote.rstrip("/").rsplit("/", 1)[-1]
        log.info("pulling %s -> %s (via %s)", remote, local, remote_tar)
        rc, _, err = ssh.ssh_exec(
            cfg.ssh_key, ip, port,
            f"cd {parent} && tar -czf {remote_tar} {base} 2>&1 || true",
        )
        if rc != 0:
            log.warning("could not tar %s on pod: %s", remote, err.strip())
            continue
        local_tar = local.parent / f".pull_{uuid.uuid4().hex[:8]}.tar.gz"
        local.parent.mkdir(parents=True, exist_ok=True)
        try:
            ssh.scp_download(cfg.ssh_key, ip, port, remote_tar, local_tar)
            if not local_tar.exists():
                log.warning("scp_download produced no file at %s", local_tar)
                continue
            with tarfile.open(local_tar, "r:gz") as tar:
                names = tar.getnames()
                log.info("extracting %d entries from %s to %s (names=%s)",
                         len(names), local_tar.name, local.parent, names)
                tar.extractall(local.parent)
            # If tar entry name differs from the desired local file name, rename.
            extracted = local.parent / base
            if extracted.exists() and extracted != local:
                if local.exists():
                    if local.is_dir():
                        import shutil
                        shutil.rmtree(local)
                    else:
                        local.unlink()
                extracted.rename(local)
        except Exception as e:
            log.warning("pull of %s failed: %s", remote, e)
        finally:
            if local_tar.exists():
                local_tar.unlink()
            ssh.ssh_exec(cfg.ssh_key, ip, port, f"rm -f {remote_tar}")


def run(
    spec: RunSpec,
    config: RunPodConfig | None = None,
    *,
    on_event: Optional[EventSink] = None,
    run_num: int = 1,
) -> RunResult:
    cfg = config or load_config()
    pod_mod.init_sdk(cfg)

    name = spec.name or _auto_name()
    run_id = _gen_run_id()
    experiment_id = spec.experiment_id or name
    t0 = time.time()
    run_dir = spec.artifacts_dir / "runs" / experiment_id / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    log_file = run_dir / "run.log"
    remote_stdout = f"{spec.workdir}/pod_stdout.log"
    remote_stderr = f"{spec.workdir}/pod_stderr.log"
    local_stdout = run_dir / "pod_stdout.log"
    local_stderr = run_dir / "pod_stderr.log"

    registry.register(registry.RunHandle(
        run_num=run_num, run_id=run_id, name=name, experiment_id=experiment_id,
        gpu_type=cfg.gpu_type, log_file=log_file,
        pod_stdout_remote=remote_stdout, pod_stderr_remote=remote_stderr,
        pod_stdout_local=local_stdout, pod_stderr_local=local_stderr,
    ))

    def emit(evt: RunEvent) -> None:
        if on_event is not None:
            try:
                on_event(evt)
            except Exception:
                log.exception("event sink raised")

    def set_status(status: str) -> None:
        registry.update(run_num, status=status)
        emit(StatusChange(run_num=run_num, run_id=run_id, status=status))

    bridge = _LogBridge(run_num=run_num, run_id=run_id, emit=emit) if on_event else None
    if bridge is not None:
        logging.getLogger().addHandler(bridge)

    pod_id: Optional[str] = None
    exit_code: Optional[int] = None
    status = "error"
    error: Optional[str] = None
    metrics_stop: Optional[threading.Event] = None
    metrics_thread: Optional[threading.Thread] = None
    total_cost = 0.0

    log.info("=== run start: name=%s run_dir=%s ===", name, run_dir)
    try:
        set_status("loading")
        conn = pod_mod.connect(cfg, name=name, timeout_s=spec.timeout_ready_s)
        pod_id = conn.pod_id
        registry.update(run_num, pod_id=pod_id, ip=conn.ip, ssh_port=conn.ssh_port)
        emit(PodCreated(
            run_num=run_num, run_id=run_id, pod_id=pod_id,
            gpu_type=cfg.gpu_type, ip=conn.ip, ssh_port=conn.ssh_port,
        ))

        _wait_for_ssh(cfg, conn.ip, conn.ssh_port)

        if on_event is not None:
            metrics_stop = threading.Event()
            metrics_thread = threading.Thread(
                target=_metrics_loop,
                args=(cfg, conn, run_num, run_id, pod_id, t0, emit, metrics_stop),
                daemon=True, name=f"metrics-{run_id}",
            )
            metrics_thread.start()

        with tempfile.TemporaryDirectory(prefix="runpod_runner_") as td:
            tmp = Path(td)
            set_status("packaging")
            tarball, has_wheelhouse = _prepare_bundle(spec, tmp)

            set_status("uploading")
            _upload_bundle(cfg, conn.ip, conn.ssh_port, tarball, spec.workdir)
            _upload_extras(cfg, conn.ip, conn.ssh_port, spec.uploads)

            set_status("installing")
            _install_deps(cfg, conn.ip, conn.ssh_port, spec.workdir, has_wheelhouse)
            _run_startup(cfg, conn.ip, conn.ssh_port, spec.workdir)

            set_status("running")
            exit_code = _run_main(
                cfg, conn.ip, conn.ssh_port, spec,
                remote_stdout=remote_stdout, remote_stderr=remote_stderr,
            )
            status = "success" if exit_code == 0 else "failed"

            # Give the pod's sshd a moment to settle after the PTY session.
            # RunPod's sshd occasionally rate-limits new connections for a
            # few seconds after a PTY session closes; a longer pause here
            # dramatically reduces retries during post-run fetches.
            time.sleep(5.0)

            if spec.pulls:
                set_status("downloading")
            _fetch_all(
                cfg, conn.ip, conn.ssh_port,
                pod_stdout=(remote_stdout, local_stdout),
                pod_stderr=(remote_stderr, local_stderr),
                pulls=list(spec.pulls),
                scratch_dir=tmp,
            )

    except Exception as e:
        log.exception("run failed")
        error = str(e)
        status = "error"
    finally:
        if metrics_stop is not None:
            metrics_stop.set()
        if metrics_thread is not None:
            metrics_thread.join(timeout=2)
        if pod_id:
            total_cost = _approx_total_cost(pod_id, t0)
            if not spec.keep_alive:
                pod_mod.terminate_pod(pod_id)
        if bridge is not None:
            logging.getLogger().removeHandler(bridge)

    duration = time.time() - t0
    log.info("=== run end: status=%s rc=%s duration=%.1fs cost=$%.2f ===",
             status, exit_code, duration, total_cost)

    # Persist a machine-readable summary
    try:
        (run_dir / "metadata.json").write_text(json.dumps({
            "run_num": run_num, "run_id": run_id, "name": name,
            "experiment_id": experiment_id, "status": status,
            "exit_code": exit_code, "error": error,
            "duration_s": duration, "total_cost_usd": total_cost,
            "pod_id": pod_id, "image": cfg.image, "gpu_type": cfg.gpu_type,
            "cmd": spec.cmd, "metadata": spec.metadata,
        }, indent=2, default=str), encoding="utf-8")
    except Exception as e:
        log.warning("could not write metadata.json: %s", e)

    registry.update(run_num, status=status)
    emit(StatusChange(run_num=run_num, run_id=run_id, status=status))
    emit(Finished(
        run_num=run_num, run_id=run_id,
        exit_code=exit_code if exit_code is not None else -1,
        status=status, error=error, duration_s=duration,
        total_cost_usd=total_cost,
    ))
    return RunResult(
        name=name, pod_id=pod_id, exit_code=exit_code, status=status,
        error=error, duration_s=duration, run_dir=run_dir,
        total_cost_usd=total_cost,
    )


def _approx_total_cost(pod_id: str, t0: float) -> float:
    rate = pod_mod.get_cost_per_hr(pod_id)
    return rate * ((time.time() - t0) / 3600.0)


# ---- helpers ---------------------------------------------------------------


class _LogBridge(logging.Handler):
    """Forward stdlib log records as LogLine events."""

    def __init__(self, *, run_num: int, run_id: str, emit: EventSink) -> None:
        super().__init__(level=logging.INFO)
        self._run_num = run_num
        self._run_id = run_id
        self._emit = emit

    def emit(self, record: logging.LogRecord) -> None:
        try:
            name = record.name or ""
            if name.startswith("remote.job.stderr") or name.endswith(".stderr"):
                source = "stderr"
            elif name.startswith("remote.job") or name == "remote.job":
                source = "stdout"
            elif name.startswith("remote."):
                source = name.split(".", 1)[1]
            else:
                source = "driver"
            self._emit(LogLine(
                run_num=self._run_num, run_id=self._run_id,
                source=source, level=record.levelname,
                text=record.getMessage(),
            ))
        except Exception:
            pass


def _metrics_loop(
    cfg: RunPodConfig, conn, run_num: int, run_id: str, pod_id: str,
    t0: float, emit: EventSink, stop: threading.Event,
) -> None:
    """Sample pod metrics every 4s and publish."""
    query = (
        # returns one line per GPU: "name,util,mem_used,mem_total"
        "nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total "
        "--format=csv,noheader,nounits 2>/dev/null || true ; echo '---CPU---' ; "
        "top -bn1 | awk '/%Cpu/ {print 100-$8; exit}' ; echo '---MEM---' ; "
        "awk '/MemTotal/ {t=$2} /MemAvailable/ {a=$2} END {print (t-a)/t*100}' "
        "/proc/meminfo"
    )
    while not stop.is_set():
        rc, out, _ = ssh.ssh_exec(cfg.ssh_key, conn.ip, conn.ssh_port, query)
        if rc == 0 and out:
            try:
                gpus: list[dict] = []
                cpu = 0.0
                ram = 0.0
                section = "gpu"
                for line in out.splitlines():
                    line = line.strip()
                    if line == "---CPU---":
                        section = "cpu"
                        continue
                    if line == "---MEM---":
                        section = "mem"
                        continue
                    if not line:
                        continue
                    if section == "gpu":
                        parts = [p.strip() for p in line.split(",")]
                        if len(parts) >= 4:
                            name, util, used, total = parts[:4]
                            try:
                                mem_pct = (float(used) / float(total)) * 100.0 if float(total) else 0.0
                            except Exception:
                                mem_pct = 0.0
                            gpus.append({
                                "name": name,
                                "util_pct": float(util) if util.replace(".", "", 1).isdigit() else 0.0,
                                "mem_pct": mem_pct,
                            })
                    elif section == "cpu":
                        try:
                            cpu = float(line)
                        except ValueError:
                            pass
                    elif section == "mem":
                        try:
                            ram = float(line)
                        except ValueError:
                            pass
                rate = pod_mod.get_cost_per_hr(pod_id)
                cost_so_far = rate * ((time.time() - t0) / 3600.0)
                emit(Metrics(
                    run_num=run_num, run_id=run_id,
                    cpu_pct=cpu, gpus=gpus, ram_pct=ram,
                    cost_per_hr=rate, cost_usd=cost_so_far,
                ))
            except Exception as e:
                log.debug("metrics parse failed: %s", e)
        stop.wait(4.0)
