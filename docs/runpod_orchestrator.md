# Runpod Orchestrator — Design Document

Status: Draft · Owner: `runpod_runner` · Last updated: 2026-04-21

---

## 1. Overview

**Runpod Orchestrator** is a standalone Python package and CLI that
provisions short-lived GPU pods on [RunPod](https://runpod.io), runs a
user-supplied job on them (a torch training loop, an evaluation sweep,
a one-shot shell command, …), streams results and telemetry back to the
operator, and tears the pods down when finished.

It has two front-ends over the same core runner:

1. **CLI** — a minimal, non-interactive command-line interface. It
   prints essentials (experiment name, web-UI URL, per-run status
   transitions, final summary) and nothing more. Designed to be piped,
   tee'd, or run under `nohup` without fighting a TTY.
2. **Web UI** — a browser dashboard served over a randomly-assigned
   WebSocket port (see [docs/gui.png](gui.png)). This is the primary
   operator surface. Multiple operators can attach simultaneously, and
   multiple orchestrator instances can run in parallel without
   colliding.

The CLI exposes the web-UI URL on startup; all rich interaction
(filtering, tailing logs, inspecting artifacts, killing pods) happens
there. The CLI is a thin status printer over the same event stream the
web UI consumes; no orchestration logic lives in either front-end.

### 1.1 Goals

- **Reproducibility.** A run is fully described by a `RunSpec`
  (requirements + modules + cmd + env + artifacts), so re-running is a
  one-liner.
- **Cost control.** Pods are terminated as soon as the job exits.
  Cost is surfaced live in the UI. Budgets can hard-cap spend.
- **Observability.** Raw pod-side `stdout` / `stderr`, driver-side
  logs, GPU/CPU/memory telemetry, and run metadata are all addressable
  and downloadable.
- **Composability.** The library is importable — anything the CLI/UI
  can do is available from Python.
- **Resilience.** Orphan pods must be recoverable; operator Ctrl-C
  must not leak billable resources.

### 1.2 Non-goals (Phase 1)

- Multi-node / distributed training across pods.
- Persistent, long-lived pods (“always on” dev boxes).
- An auth/multi-tenant web UI. The web UI is single-user, localhost-first.

---

## 2. Glossary

| Term | Meaning |
|---|---|
| **Pod** | A RunPod-managed container with one or more GPUs. |
| **RunSpec** | Declarative description of a single job (cmd, env, deps, uploads, pulls, timeout, budget). |
| **Run** | One instantiation of a RunSpec against one Pod. |
| **Experiment** | A named group of Runs sharing a common intent (e.g. a sweep). |
| **Bundle** | The tar.gz uploaded to the pod — `requirements.txt`, optional `wheelhouse/`, optional `startup.sh`, any `modules/`. |
| **Driver** | The local process running the orchestrator. |
| **Artifact** | A file or directory produced by the job, pulled back from the pod on completion. |

---

## 3. High-level Architecture

```
            ┌───────────────────────────────────────────────────┐
            │                  Driver (local)                   │
            │                                                   │
  CLI ──────┤ ┌───────────┐  ┌──────────┐  ┌───────────────┐   │
  Browser ──┤ │ Web UI    │◀─┤  Event   │◀─┤  runner.run() │   │
   (WS) ◀───┤ │ (FastAPI) │  │  bus     │  │  per-RunSpec  │   │
            │ │  + stdout │  │ (Queue)  │  │  orchestrator │   │
            │ │   printer │  │          │  │               │   │
            │ └───────────┘  └──────────┘  └──────┬────────┘   │
            │                                      │            │
            │        registry (RunHandle)          │            │
            │        ssh / scp helpers             │            │
            │        packaging (bundle)            │            │
            └──────────────────────────────────────┼────────────┘
                                                   │ ssh + scp
                                                   ▼
                               ┌─────────────────────────────────┐
                               │        RunPod Pod (remote)      │
                               │  /workspace/job/{startup,cmd}   │
                               │  /workspace/job/pod_stdout.log  │
                               │  /workspace/job/pod_stderr.log  │
                               │  nvidia-smi, /proc/meminfo      │
                               └─────────────────────────────────┘
```

The runner core is synchronous per-RunSpec but spawns daemon threads
for (a) the main lifecycle, (b) metrics sampling, (c) a log bridge.
All threads publish onto a single `queue.Queue` of `RunEvent`
subclasses; the UI is a consumer.

---

## 4. RunSpec — the contract

```python
@dataclass
class RunSpec:
    cmd: str                              # e.g. "python train.py --epochs 10"
    name: Optional[str] = None            # default: auto "job-YYYYMMDD-HHMMSS-<hex>"
    workdir: str = "/workspace/job"
    requirements: Optional[Path] = None   # requirements.txt
    modules: list[Path] = field(default_factory=list)  # local packages
    startup_script: Optional[Path] = None
    uploads: list[tuple[Path, str]] = field(default_factory=list)
    pulls:   list[tuple[str, Path]] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    forward_env: list[str] = field(default_factory=list)
    env_blocklist: tuple[str, ...] = DEFAULT_ENV_BLOCKLIST
    timeout_ready_s: int = 600
    budget_usd: Optional[float] = None
    keep_alive: bool = False
    artifacts_dir: Path = Path("artifacts")
```

Every knob the user can twist is a field on `RunSpec`. There is no
global mutable state.

---

## 5. Pod lifecycle

A single run proceeds through a state machine:

```
pending → loading → packaging → uploading → installing
                                               ↓
                                           (startup.sh?)
                                               ↓
                                            running
                                               ↓
                                          downloading
                                               ↓
                                 ┌──────┴──────┬──────────┐
                              success        failed     error
```

Orthogonal terminal states `stopped` (operator killed) and `stuck`
(metrics/SSH timed out) can be reached from any active state.

Each transition emits a `StatusChange` event.

Pod termination is run in `finally`: even unhandled exceptions from the
driver process guarantee the pod is torn down (unless
`keep_alive=True`).

---

## 6. Configuration

### 6.1 Environment (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `RUNPOD_API_KEY` | *(required)* | RunPod REST API token |
| `RUNPOD_GPU_TYPE` | `NVIDIA GeForce RTX 4090` | GPU type ID |
| `RUNPOD_IMAGE` | `runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04` | Default container image |
| `RUNPOD_VOLUME_SIZE` | `20` | Persistent volume (GB) |
| `RUNPOD_CONTAINER_DISK` | `10` | Scratch disk (GB) |
| `RUNPOD_CLOUD_TYPE` | `SECURE` | `SECURE` or `COMMUNITY` |
| `RUNPOD_SSH_KEY` | `~/.ssh/runpod` | Private key path |

All are overridable per-invocation via CLI flags or `RunPodConfig`.

### 6.2 Default image policy

`runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04` is the
default for `--run-torch-job`. Any DockerHub image may be supplied via
`--image` or the `RUNPOD_IMAGE` env var; `--run-image-job` targets an
explicitly user-supplied image.

---

## 7. CLI surface

Single entrypoint: `runpod-runner`. All commands support `--help`.

### 7.1 Commands

| Command | Purpose |
|---|---|
| `gpu-check` | Provision a pod, run the bundled GPU smoke test, tear down. |
| `run` | Execute an arbitrary `RunSpec` declared on the command line. |
| `run-torch-job` | Convenience wrapper: uses default torch image, accepts `--modules`, `--requirements`, `--venv`, and a function entry point. |
| `run-image-job` | Same as `run-torch-job` but requires an explicit `--image`. |
| `run-torch-batch` | Execute a list of torch jobs from a YAML/JSON manifest **concurrently** (each run is its own pod; all launched in parallel, bounded by `--max-concurrency`). |
| `run-image-batch` | Same as `run-torch-batch` for arbitrary images. |
| `attach` | Re-attach the CLI to a running orchestrator process (reads the same event bus the web UI is subscribed to). |
| `gc` | List and optionally terminate orphan pods under this account. |

### 7.2 Common flags

- `--web-ui / --no-web-ui` — expose the browser dashboard on a random
  free port (default **on**).
- `--web-ui-host` — bind address (default `127.0.0.1`).
- `--web-ui-port` — pin a specific port instead of picking randomly.
- `-v / -vv / -vvv` — increase CLI verbosity.
- `--quiet` — suppress everything except the web-UI URL and the final
  summary line. Useful for scripting.
- `--artifacts-dir` — override default `artifacts/`.
- `--budget USD` — per-run hard cap.
- `--keep-alive` — don't terminate the pod on finish (dev only).

### 7.3 Experiment naming

Every invocation has an `experiment_id`. If not supplied via `--name`,
a random three-word phrase is generated (`brave-ember-114`). The
phrase doubles as a stable directory name under
`artifacts/runs/<experiment_id>/`.

---

## 8. CLI output

The CLI is intentionally minimal: one line per significant event, no
progress bars, no cursor tricks, no alternate screen. Everything that
would warrant a TUI lives in the web UI instead.

### 8.1 Startup banner

```
runpod-orchestrator  (v0.3.0)
  experiment:  brave-ember-114
  artifacts:   artifacts/runs/brave-ember-114/
  web UI:      http://127.0.0.1:54321   (token: 9f1c…)
  runs:        12 queued
```

The web-UI URL is emitted on stdout before any run work starts so it
can be scraped by a wrapper script.

### 8.2 Event stream

Each event from the bus is rendered as a single line:

```
2026-04-21 17:02:11  [run  1] loading       gpu=RTX 4090
2026-04-21 17:02:24  [run  1] packaging
2026-04-21 17:02:38  [run  1] uploading     pod=3xJ8Y ip=1.2.3.4:22013
2026-04-21 17:02:55  [run  1] installing
2026-04-21 17:03:09  [run  1] running
2026-04-21 17:11:42  [run  1] success       rc=0 duration=9m27s  cost=$0.78
```

`--quiet` collapses this to just the URL and the final per-run summary
line.

### 8.3 Final summary

At the end the CLI prints a one-shot table:

```
 summary
  runs     : 12
  success  : 10
  failed   : 1
  error    : 1
  total $  : 7.42
  duration : 48m11s
  artifacts: artifacts/runs/brave-ember-114/
```

Then exits with rc=0 if every run succeeded, rc=1 otherwise.

### 8.4 Signal handling

Ctrl-C (SIGINT) is intercepted:

- **First Ctrl-C** — logs `shutting down: terminating N live pod(s)`
  and starts graceful termination.
- **Second Ctrl-C within 2 s** — aborts cleanup and exits immediately
  (pods will be swept by `runpod-runner gc`).

---

## 9. Web UI (browser) — primary operator surface

Layout follows [docs/gui.png](gui.png). Four components:

### 9.1 Banner

- Project title: **RUNPOD Orchestrator**
- Brand icon (provided)
- Global actions on the right. Phase 1 has one: **Kill All** (skull icon)

### 9.2 Metadata panel

| Field | Example |
|---|---|
| Experiment Name | `experiment 1` |
| Total Runs (+ progress bar) | `11 / 12 (active capacity)` |
| Project Cost | `$5.40 / $8.00` + spinner while billing updates |
| Job Image | `runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04` |

### 9.3 Status panel

Run instance table. Columns:

- **ID** — monotonically-increasing run number.
- **Pod ID** — from RunPod SDK.
- **Run ID** — assigned by this module (first 8 chars of run name).
- **Status** — one of `running | success | failed | waiting | loading | stuck | stopped | error`. Each status has a distinct color.
- **Type** — GPU model (hover reveals full VRAM/CPU/memory spec). Multi-GPU pods list every device in the same cell (e.g. `A100 × 2`).
- **CPU[%] / GPU[%] / MEM[%]** — sparkline + current value + bar. For multi-device pods each device renders its own mini-sparkline stacked inside the cell.
- **Cost[$]** — running total; sparkline shows cost/min. Color shifts from green → amber → red as **account balance** approaches zero (`> $2 ok`, `$0.50–$2 warn`, `< $0.50 danger`).
- **Duration[min]** — wall-clock.
- **Actions** — icon buttons (hover shows description):
  `stop`, `kill`, `escalate`. **Escalate is user-pushed only** — it
  re-queues the run's spec at the next GPU tier but requires an
  explicit operator click; there is no automatic re-tier on OOM.

### 9.4 Detailed view panel

Appears after selecting a row, context-switches per selection.

Four tabs:

1. **Stdout** — streaming tail, auto-scrolled to bottom.
2. **Stderr** — streaming tail, auto-scrolled to bottom.
3. **Metadata** — pretty-printed JSON (optional user-supplied extras).
4. **Artifacts** — list of files under `artifacts/runs/<exp>/<run>/`
   with per-file download buttons.

### 9.5 Transport

- FastAPI + `websockets` for the server.
- Random free port picked at startup; link printed in the CLI banner:

  ```
  web UI: http://localhost:54321   (token: 9f1c…)
  ```

- Multiple orchestrator processes ⇒ multiple ports ⇒ no clash.
- **In-memory state only.** The server keeps a bounded ring buffer of
  the last N events and replays it to new connections so a browser
  refresh doesn't lose state. There is no on-disk event log and no
  cross-process persistence; when the driver exits, the web UI dies
  with it. If you need a record of a run, check `artifacts/runs/…/`.

---

## 10. Artifact transport

Artifacts are ordinary filesystem paths on the pod. They are declared
on the `RunSpec`:

```python
pulls = [("/workspace/job/out/model.ckpt", Path("artifacts/models/model.ckpt"))]
```

On run completion the pod-side path is `tar -czf`'d and `scp`'d down
to the local path. Directories are preserved.

### 10.1 Local layout

```
artifacts/
└── runs/
    └── <experiment_id>/
        └── <run_id>/
            ├── run.log            # driver-side log
            ├── pod_stdout.log     # raw pod stdout (tee'd)
            ├── pod_stderr.log     # raw pod stderr (tee'd)
            ├── metadata.json      # RunSpec + final RunResult
            └── <user artifacts>/
```

### 10.2 Pod-side capture

The job command is wrapped with bash process substitution so raw
stdout/stderr are captured **on the pod**:

```bash
{ <cmd> ; } > >(tee /workspace/job/pod_stdout.log) \
           2> >(tee /workspace/job/pod_stderr.log >&2)
```

Both files are `scp`'d to `run_dir/` on completion; they're also
streamed live to the web UI's **Stdout** / **Stderr** tabs while the
job is running.

---

## 11. Packaging & dependencies

### 11.1 Bundle layout

```
bundle.tar.gz
├── requirements.txt      # merged from --requirements + modules' deps
├── wheelhouse/           # optional; pre-built wheels for offline install
│   └── *.whl
├── startup.sh            # optional user script, run before main cmd
└── <modules/>            # any local packages
```

### 11.2 Wheelhouse (default, preferred)

`pip wheel --platform manylinux_2_28_x86_64 --python-version 310` is
run locally against the merged requirements. If the cross-build
succeeds, the pod installs offline via
`pip install --no-index --find-links wheelhouse -r requirements.txt`
(fast, deterministic, no network needed in the pod).

If the local cross-build fails (e.g. a package with no manylinux
wheel), we fall back to an online install on the pod.

### 11.3 Source of requirements

`run-torch-job` / `run-image-job` accept, in decreasing precedence:

1. `--requirements <path>` — explicit `requirements.txt`.
2. `--venv <path>` — freeze the referenced venv with
   `pip freeze --path`.
3. `--modules <pkg1> <pkg2> …` — infer deps via
   [`pip-tools`](https://github.com/jazzband/pip-tools) /
   dependency introspection.

Exactly one is required per job.

---

## 12. Environment forwarding

Selected variables from the driver's shell are exported on the pod via
an `export K=V …` preamble. A blocklist filters out:

- `PATH`, `APPDATA`, `SSH_*`, `CONDA_*`, `VIRTUAL_ENV`, …
- anything that would leak driver-side identity/paths.

The remote preamble also forces UTF-8:

```bash
export PYTHONUNBUFFERED=1
export PYTHONIOENCODING=utf-8
export LC_ALL=C.UTF-8 LANG=C.UTF-8
```

Rationale: Windows driver emits `Δ`, `∞`, and tqdm block chars; without
this, `cp1252` crashes the child's `print`.

---

## 13. Metrics

A single daemon thread per run polls over the same SSH connection
every 4 s:

| Metric | Source |
|---|---|
| GPU util, GPU mem | `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total` |
| CPU util | `top -bn1 \| awk …` |
| RAM util | `/proc/meminfo` |
| Cost / hr | RunPod SDK `pod.costPerHr` |

Samples are pushed as `Metrics` events. The UI keeps a ring buffer
per run for the sparkline.

---

## 14. Events

All UI updates flow through typed events on a shared queue:

```python
@dataclass
class RunEvent: run_num: int; run_id: str

@dataclass class StatusChange(RunEvent): status: str
@dataclass class PodCreated  (RunEvent): pod_id: str; gpu_type: str
@dataclass class LogLine     (RunEvent): source: str; level: str; text: str
@dataclass class Metrics     (RunEvent): cpu: float; gpu: float; mem: float; cost: float; ts: float
@dataclass class Finished    (RunEvent): exit_code: int; status: str; error: Optional[str]; duration_s: float
```

The web UI serializes these to JSON and pushes over the socket.

---

## 15. Registry

Process-global dict `run_num -> RunHandle` used by the UI to address
live runs without threading state through every call:

```python
@dataclass
class RunHandle:
    run_num: int
    run_id: str
    name: str
    pod_id: Optional[str]
    ip: Optional[str]
    ssh_port: Optional[int]
    log_file: Optional[Path]
    pod_stdout_remote: Optional[str]
    pod_stderr_remote: Optional[str]
    pod_stdout_local:  Optional[Path]
    pod_stderr_local:  Optional[Path]
    status: str
```

Guarded by a `threading.Lock`.

---

## 16. Error handling & recovery

- **SSH dead** → mark `stuck`, attempt one `ssh_check` retry, then
  terminate.
- **Dependency install fails** → capture pip log into `run.log`, abort,
  terminate.
- **Job exits non-zero** → status `failed`, artifacts still pulled,
  pod terminated.
- **Driver crash (unhandled exception)** → `finally` block terminates
  every pod created in this process.
- **Operator Ctrl-C** (twice) → terminate all, exit.
- **Orphans** → `runpod-runner gc` lists pods under the account older
  than N hours with no active SSH session, offers to terminate.

---

## 17. Tech stack

### 17.1 Runtime & tooling

All toolchain dependencies — Python, Node, npm — are pinned and
installed via [**pixi**](https://pixi.sh). Developers do not install
anything globally; `pixi install` reproduces the full environment
cross-platform (Windows / macOS / Linux).

`pixi.toml` declares:

```toml
[project]
name    = "runpod_orchestrator"
channels = ["conda-forge"]
platforms = ["win-64", "linux-64", "osx-arm64"]

[dependencies]
python  = "3.11.*"
nodejs  = ">=20"        # brings npm along
uv      = "*"           # Python package management
openssh = "*"           # ssh/scp binaries

[tasks]
install-py = "uv sync"
install-ui = "npm --prefix web install"
dev-ui     = "npm --prefix web run dev"
build-ui   = "npm --prefix web run build"
dev        = { depends-on = ["install-py", "install-ui"] }
```

Every CLI command in this document is invoked under `pixi run`
(e.g. `pixi run runpod-runner gpu-check`).

### 17.2 Backend (Python)

| Concern | Choice | Why |
|---|---|---|
| CLI | `typer` | Rich type-based UX, automatic `--help`. |
| Web UI server | `fastapi` + `uvicorn` + `websockets` | Simple, async, batteries-included; serves the React bundle from `web/dist/`. |
| SSH / SCP | system `ssh` / `scp` binaries (via `subprocess`) | PTY (`-tt`) for line-buffered remote Python; works on Win/macOS/Linux identically. |
| RunPod API | `runpod-python` (>= 1.7) | Official SDK. |
| Python packaging | `hatchling` + `uv` (managed by pixi) | Fast, PEP-621 native. |
| Config | `python-dotenv` | `.env` loading. |
| Encoding | explicit `utf-8` + `PYTHONUTF8=1` | Avoids Windows `cp1252` traps. |
| Windows TLS | `pip-system-certs` | Corporate MITM CA compatibility. |

### 17.3 Frontend (web UI)

| Concern | Choice | Why |
|---|---|---|
| Framework | **React 18** + TypeScript + Vite | Mainstream, fast HMR, trivially embeddable. |
| Table | **TanStack Table** (`@tanstack/react-table`) | Headless, virtualized, column-level control for the sparkline cells. |
| Data fetching / cache | **TanStack Query** over the WebSocket event stream | Replays optimistic updates, handles reconnects. |
| Styling | **Tailwind CSS** | Utility-first; matches the dark palette in `docs/gui.png` without bespoke CSS. |
| Icons | **Hand-rolled inline SVG** in `web/src/icons/` | No third-party dependency; exact visual match to the mock (skull for Kill All, play/stop/kill/escalate icons for the actions column, file-type icons for the artifacts tab). |
| Sparklines | Pure SVG, no chart library | Keeps bundle small; GPU/CPU/MEM/Cost all share one component. |
| Status badges | Tailwind + a local `statusColor()` helper | `running`=emerald, `success`=green, `failed`=red, `waiting`=slate, `loading`=amber, `stuck`=fuchsia, `stopped`=zinc, `error`=rose. |
| JSON viewer (Metadata tab) | **Custom `<JsonView />`** using a tiny tokenizer + Tailwind classes (keys, strings, numbers, booleans, null, punctuation) with collapse toggles. No runtime library. |
| Stdout / Stderr viewer | **Custom `<LogView />`** — virtualized list, auto-tail, ANSI-escape parser, and rule-based syntax highlighting: timestamps, log levels (`INFO`/`WARN`/`ERROR`), Python tracebacks (file:line, exception name), tqdm progress bars (collapsed to the latest line), URLs. Stderr reuses the same component with a red accent. |

### 17.4 Directory layout

```
runpod_runner/
  pixi.toml
  pyproject.toml              # Python package
  src/runpod_runner/...       # backend
  web/                        # frontend (React + Tailwind)
    package.json
    vite.config.ts
    tailwind.config.js
    src/
      icons/                  # inline SVGs
      components/
        StatusTable.tsx       # TanStack Table
        JsonView.tsx          # custom JSON highlighter
        LogView.tsx           # custom stdout/stderr highlighter
        Sparkline.tsx
      hooks/useEventStream.ts # WebSocket → TanStack Query
      App.tsx
    dist/                     # built output, served by FastAPI
  docs/
    runpod_orchestrator.md
    gui.png
```

---

## 18. Decisions (previously open questions)

- **Auto-escalation — not automatic.** Re-queueing a failed run on a
  bigger GPU is **user-pushed only**, via the `escalate` action in the
  web UI. The driver never chooses a tier on the operator's behalf.
- **State persistence — in-memory only.** No SQLite, no on-disk event
  log, no cross-process replay. The server keeps a bounded ring
  buffer for reconnecting browsers, and that's it. If a run's history
  matters, read it from `artifacts/runs/…/`.
- **Multi-GPU pods — shown inline.** The Type / GPU% / MEM% cells
  render **every** device on the pod stacked in the same column
  (sparkline + number per device); no extra columns, no extra rows.
  CPU% is a single aggregate cell.
- **Budget enforcement — display-only, color-coded.** `--budget` does
  **not** hard-terminate. The Project Cost field transitions green →
  amber → red as the remaining account balance shrinks, giving the
  operator a visual cue without risking an abrupt kill during a
  critical step.
- **Batch execution — concurrent, not sequential.** `run-torch-batch`
  and `run-image-batch` launch every job in the manifest in parallel
  (one pod per run), bounded by `--max-concurrency`. Each run is
  independent; one failure does not block the rest.
