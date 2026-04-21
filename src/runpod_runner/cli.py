"""Minimal CLI: printer + web server launcher."""
from __future__ import annotations

import json
import logging
import random
import signal
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional

import typer

from . import registry
from . import pod as pod_mod
from .batch import run_batch
from .config import load_config
from .events import ExperimentMeta, Finished, LogLine, Metrics, PodCreated, RunEvent, StatusChange
from .jobs import RunSpec
from .logging_setup import setup_logging
from .packaging import resolve_module
from .runner import run as run_one
from .web_server import WebServer

app = typer.Typer(
    add_completion=False,
    pretty_exceptions_enable=False,
    help="Runpod Orchestrator — run GPU jobs on RunPod.",
)

log = logging.getLogger(__name__)


_VERBOSITY = 1  # set by callback


@app.callback()
def _root(
    verbose: int = typer.Option(0, "-v", "--verbose", count=True),
    quiet: bool = typer.Option(False, "--quiet"),
) -> None:
    global _VERBOSITY
    _VERBOSITY = 0 if quiet else 1 + verbose


_ADJ = ["brave", "calm", "wild", "sleek", "bright", "quiet", "bold", "keen", "swift", "lucky"]
_NOUN = ["ember", "river", "moth", "glacier", "comet", "harbor", "meadow", "quartz", "cedar", "falcon"]


def _random_name() -> str:
    return f"{random.choice(_ADJ)}-{random.choice(_NOUN)}-{random.randint(100, 999)}"


# ---- printer ---------------------------------------------------------------


class _Printer:
    """Minimal single-line-per-event CLI printer."""

    def __init__(self, *, quiet: bool = False) -> None:
        self.quiet = quiet
        self._results: dict[int, dict] = {}
        self._lock = threading.Lock()

    def __call__(self, evt: RunEvent) -> None:
        if self.quiet:
            if isinstance(evt, Finished):
                self._on_finished(evt)
            return
        ts = time.strftime("%H:%M:%S", time.localtime(evt.ts))
        tag = f"[run {evt.run_num:>2}]"
        if isinstance(evt, StatusChange):
            print(f"{ts}  {tag} {evt.status}")
        elif isinstance(evt, PodCreated):
            print(f"{ts}  {tag} pod={evt.pod_id} gpu={evt.gpu_type} ip={evt.ip}:{evt.ssh_port}")
        elif isinstance(evt, Finished):
            self._on_finished(evt)
        elif isinstance(evt, LogLine):
            if evt.source in ("stdout", "stderr"):
                print(f"{ts}  {tag} {evt.source[:3]} | {evt.text}")
            elif evt.source == "driver" and evt.level in ("WARNING", "ERROR", "CRITICAL"):
                print(f"{ts}  {tag} {evt.level.lower():<7} | {evt.text}")
        # Metrics are silent on the CLI — the web UI has them

    def _on_finished(self, evt: Finished) -> None:
        with self._lock:
            self._results[evt.run_num] = {
                "status": evt.status, "rc": evt.exit_code,
                "duration_s": evt.duration_s, "cost": evt.total_cost_usd,
                "error": evt.error,
            }
        ts = time.strftime("%H:%M:%S", time.localtime(evt.ts))
        dur = _fmt_duration(evt.duration_s)
        print(
            f"{ts}  [run {evt.run_num:>2}] {evt.status} "
            f"rc={evt.exit_code} duration={dur} cost=${evt.total_cost_usd:.2f}"
        )
        if evt.error:
            print(f"{ts}  [run {evt.run_num:>2}] error: {evt.error}")

    def summary(self) -> int:
        with self._lock:
            results = dict(self._results)
        n = len(results)
        if n == 0:
            return 0
        success = sum(1 for r in results.values() if r["status"] == "success")
        failed = sum(1 for r in results.values() if r["status"] == "failed")
        errored = sum(1 for r in results.values() if r["status"] == "error")
        total_cost = sum(r["cost"] for r in results.values())
        total_dur = max((r["duration_s"] for r in results.values()), default=0.0)
        print()
        print(" summary")
        print(f"  runs     : {n}")
        print(f"  success  : {success}")
        print(f"  failed   : {failed}")
        print(f"  error    : {errored}")
        print(f"  total $  : {total_cost:.2f}")
        print(f"  duration : {_fmt_duration(total_dur)}")
        return 0 if (failed == 0 and errored == 0) else 1


def _fmt_duration(secs: float) -> str:
    secs = int(secs)
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h{m:02d}m{s:02d}s"
    if m:
        return f"{m}m{s:02d}s"
    return f"{s}s"


# ---- startup helpers -------------------------------------------------------


def _print_banner(
    *, experiment: str, artifacts: Path, web: Optional[WebServer], total_runs: int,
) -> None:
    from . import __version__
    print(f"runpod-orchestrator  (v{__version__})")
    print(f"  experiment:  {experiment}")
    print(f"  artifacts:   {artifacts}/runs/{experiment}/")
    if web is not None:
        print(f"  web UI:      {web.url}")
    print(f"  runs:        {total_runs} queued")
    print()


def _install_sigint(
    *, on_first: callable, on_second: callable, window_s: float = 2.0,
) -> None:
    state = {"t": 0.0}

    def handler(signum, frame):
        now = time.monotonic()
        if now - state["t"] < window_s:
            on_second()
            sys.exit(1)
        state["t"] = now
        on_first()

    signal.signal(signal.SIGINT, handler)


def _maybe_web(enable: bool, host: str, port: Optional[int]) -> Optional[WebServer]:
    if not enable:
        return None
    srv = WebServer(host=host, port=port)
    srv.start()
    return srv


# ---- commands --------------------------------------------------------------


@app.command("gpu-check")
def gpu_check_cmd(
    name: Optional[str] = typer.Option(None, "--name"),
    gpu_type: Optional[str] = typer.Option(None, "--gpu-type"),
    image: Optional[str] = typer.Option(None, "--image"),
    ssh_key: Optional[Path] = typer.Option(None, "--ssh-key"),
    keep_alive: bool = typer.Option(False, "--keep-alive"),
    timeout: int = typer.Option(600, "--timeout"),
    artifacts_dir: Path = typer.Option(Path("artifacts"), "--artifacts-dir"),
    web_ui: bool = typer.Option(True, "--web-ui/--no-web-ui"),
    web_ui_host: str = typer.Option("127.0.0.1", "--web-ui-host"),
    web_ui_port: Optional[int] = typer.Option(None, "--web-ui-port"),
    budget: Optional[float] = typer.Option(None, "--budget"),
) -> None:
    """Provision a pod, run the bundled GPU smoke test, tear down."""
    final_name = name or _random_name()
    cfg = load_config(gpu_type=gpu_type, image=image, ssh_key=ssh_key)
    setup_logging(verbosity=_VERBOSITY,
                  log_file=artifacts_dir / "runs" / final_name / "driver.log",
                  console=True, quiet=_VERBOSITY == 0)

    script_src = Path(__file__).parent / "remote_scripts" / "gpu_check.py"
    spec = RunSpec(
        cmd="python /workspace/job/gpu_check.py",
        name=final_name, experiment_id=final_name,
        uploads=[(script_src, "/workspace/job/gpu_check.py")],
        timeout_ready_s=timeout, keep_alive=keep_alive,
        artifacts_dir=artifacts_dir, budget_usd=budget,
        metadata={"kind": "gpu-check"},
    )
    _execute([spec], cfg, experiment=final_name, artifacts_dir=artifacts_dir,
             web_ui=web_ui, web_ui_host=web_ui_host, web_ui_port=web_ui_port)


@app.command("run")
def run_cmd(
    cmd: str = typer.Option(..., "--cmd", help="Remote command, e.g. 'python train.py'"),
    name: Optional[str] = typer.Option(None, "--name"),
    requirements: Optional[Path] = typer.Option(None, "--requirements"),
    module: List[str] = typer.Option(
        [], "--module",
        help="repeat: local package dir OR importable name (e.g. dotenv)",
    ),
    upload: List[str] = typer.Option([], "--upload", help="repeat: LOCAL:REMOTE"),
    pull: List[str] = typer.Option([], "--pull", help="repeat: REMOTE:LOCAL"),
    forward_env: List[str] = typer.Option(
        [], "--forward-env",
        help="repeat: env var name in the local shell to re-export on the pod",
    ),
    env: List[str] = typer.Option(
        [], "--env",
        help="repeat: KEY=VALUE to set on the pod",
    ),
    startup_script: Optional[Path] = typer.Option(
        None, "--startup-script",
        help="bash script to run on the pod before the main command",
    ),
    image: Optional[str] = typer.Option(None, "--image"),
    gpu_type: Optional[str] = typer.Option(None, "--gpu-type"),
    ssh_key: Optional[Path] = typer.Option(None, "--ssh-key"),
    keep_alive: bool = typer.Option(False, "--keep-alive"),
    budget: Optional[float] = typer.Option(None, "--budget"),
    artifacts_dir: Path = typer.Option(Path("artifacts"), "--artifacts-dir"),
    web_ui: bool = typer.Option(True, "--web-ui/--no-web-ui"),
    web_ui_host: str = typer.Option("127.0.0.1", "--web-ui-host"),
    web_ui_port: Optional[int] = typer.Option(None, "--web-ui-port"),
) -> None:
    """Run a single arbitrary command on a fresh pod."""
    final_name = name or _random_name()
    cfg = load_config(gpu_type=gpu_type, image=image, ssh_key=ssh_key)
    setup_logging(verbosity=_VERBOSITY,
                  log_file=artifacts_dir / "runs" / final_name / "driver.log",
                  console=True, quiet=_VERBOSITY == 0)

    def _pairs(items: List[str]) -> list[tuple[str, str]]:
        out = []
        for it in items:
            if ":" not in it:
                raise typer.BadParameter(f"expected LOCAL:REMOTE or REMOTE:LOCAL, got {it!r}")
            l, r = it.split(":", 1)
            out.append((l, r))
        return out

    env_map: dict[str, str] = {}
    for item in env:
        if "=" not in item:
            raise typer.BadParameter(f"expected KEY=VALUE, got {item!r}")
        k, v = item.split("=", 1)
        env_map[k] = v

    spec = RunSpec(
        cmd=cmd, name=final_name, experiment_id=final_name,
        requirements=requirements, modules=[resolve_module(m) for m in module],
        uploads=[(Path(l), r) for l, r in _pairs(upload)],
        pulls=[(r, Path(l)) for r, l in _pairs(pull)],
        forward_env=list(forward_env), env=env_map,
        startup_script=startup_script,
        keep_alive=keep_alive, budget_usd=budget,
        artifacts_dir=artifacts_dir,
    )
    _execute([spec], cfg, experiment=final_name, artifacts_dir=artifacts_dir,
             web_ui=web_ui, web_ui_host=web_ui_host, web_ui_port=web_ui_port)


@app.command("run-torch-batch")
def run_torch_batch_cmd(
    manifest: Path = typer.Argument(..., exists=True, readable=True),
    name: Optional[str] = typer.Option(None, "--name"),
    max_concurrency: int = typer.Option(4, "--max-concurrency"),
    artifacts_dir: Path = typer.Option(Path("artifacts"), "--artifacts-dir"),
    web_ui: bool = typer.Option(True, "--web-ui/--no-web-ui"),
    web_ui_host: str = typer.Option("127.0.0.1", "--web-ui-host"),
    web_ui_port: Optional[int] = typer.Option(None, "--web-ui-port"),
) -> None:
    """Run a list of torch jobs concurrently (one pod each).

    Manifest is a JSON file containing a list of RunSpec-like dicts
    (`cmd`, optional `name`, `requirements`, `modules`, ...).
    """
    final_name = name or _random_name()
    cfg = load_config()
    setup_logging(verbosity=_VERBOSITY,
                  log_file=artifacts_dir / "runs" / final_name / "driver.log",
                  console=True, quiet=_VERBOSITY == 0)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    specs: list[RunSpec] = []
    for i, entry in enumerate(data):
        specs.append(RunSpec(
            cmd=entry["cmd"],
            name=entry.get("name") or f"{final_name}-{i+1:02d}",
            experiment_id=final_name,
            requirements=Path(entry["requirements"]) if entry.get("requirements") else None,
            modules=[resolve_module(m) for m in entry.get("modules", [])],
            artifacts_dir=artifacts_dir,
            metadata=entry.get("metadata", {}),
        ))
    _execute(specs, cfg, experiment=final_name, artifacts_dir=artifacts_dir,
             web_ui=web_ui, web_ui_host=web_ui_host, web_ui_port=web_ui_port,
             max_concurrency=max_concurrency)


# ---- shared execution ------------------------------------------------------


def _execute(
    specs: list[RunSpec], cfg, *, experiment: str, artifacts_dir: Path,
    web_ui: bool, web_ui_host: str, web_ui_port: Optional[int],
    max_concurrency: int = 4,
) -> None:
    registry.clear()
    web = _maybe_web(web_ui, web_ui_host, web_ui_port)
    printer = _Printer(quiet=_VERBOSITY == 0)

    def sink(evt: RunEvent) -> None:
        printer(evt)
        if web is not None:
            web.publish(evt)

    _print_banner(experiment=experiment, artifacts=artifacts_dir, web=web, total_runs=len(specs))

    # Publish experiment metadata for the web UI
    if web is not None:
        web.publish(ExperimentMeta(
            run_num=0, run_id="", experiment_id=experiment,
            image=cfg.image, total_runs=len(specs),
            account_balance_usd=pod_mod.get_account_balance(),
            console_url="https://www.runpod.io/console/pods",
        ))

    shutdown_event = threading.Event()

    def on_first():
        live = [h for h in registry.all_handles()
                if h.pod_id and h.status not in ("success", "failed", "error", "stopped")]
        print(f"\nshutting down: terminating {len(live)} live pod(s)… (Ctrl-C again to force-exit)")
        for h in live:
            if h.pod_id:
                threading.Thread(
                    target=pod_mod.terminate_pod, args=(h.pod_id,), daemon=True,
                ).start()
        shutdown_event.set()

    def on_second():
        print("force-exit; run 'runpod-runner gc' later to sweep orphans")
        try:
            if web is not None:
                web.stop(timeout=0.5)
        finally:
            import os
            os._exit(130)

    _install_sigint(on_first=on_first, on_second=on_second)

    try:
        if len(specs) == 1:
            run_one(specs[0], config=cfg, on_event=sink, run_num=1)
        else:
            run_batch(specs, config=cfg, max_concurrency=max_concurrency, on_event=sink)
    finally:
        rc = printer.summary()
        if web is not None:
            if shutdown_event.is_set():
                # User already asked to shut down — close the server immediately.
                print("stopping web server…")
                web.stop()
            else:
                print(f"  web UI:      {web.url}")
                print("  (server still running; Ctrl-C to exit)")
                try:
                    while not shutdown_event.is_set():
                        time.sleep(0.5)
                except KeyboardInterrupt:
                    pass
                print("stopping web server…")
                web.stop()
        sys.exit(rc)


if __name__ == "__main__":
    app()
