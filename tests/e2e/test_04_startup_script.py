"""E2E 04 — ``startup.sh`` writes a file before the main command runs.

The orchestrator looks for ``bundle/startup.sh`` after deps are installed
and executes it. This test writes such a script that creates
``/workspace/job/from_startup.txt``. The main command then cats the file
(to echo it into stdout logs), and we also pull the same file back to
local disk via ``RunSpec.pulls``.
"""
from __future__ import annotations

import sys
import tempfile
import textwrap
from pathlib import Path

from runpod_runner import RunSpec, load_config, run


def main() -> None:
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)

        startup = tdir / "startup.sh"
        startup.write_bytes(
            textwrap.dedent(
                """
                #!/usr/bin/env bash
                set -euo pipefail
                echo "[startup] running on $(hostname) at $(date -u +%FT%TZ)"
                mkdir -p /workspace/job
                cat > /workspace/job/from_startup.txt <<EOF
                from startup: OK
                host=$(hostname)
                cuda_devices=${CUDA_VISIBLE_DEVICES:-unset}
                EOF
                echo "[startup] wrote /workspace/job/from_startup.txt"
                """
            ).lstrip().encode("utf-8"),
        )

        out_local = tdir / "pulled" / "from_startup.txt"
        remote_out = "/workspace/job/from_startup.txt"
        cmd = f"cat {remote_out}"

        spec = RunSpec(
            cmd=cmd,
            name="e2e-04-startup",
            startup_script=startup,
            pulls=[(remote_out, out_local)],
            artifacts_dir=tdir / "artifacts",
        )

        cfg = load_config()
        result = run(spec, config=cfg, on_event=_print_status)
        if result.status != "success":
            raise RuntimeError(f"run status={result.status} rc={result.exit_code}")

        contents = out_local.read_text(encoding="utf-8")
        print("--- pulled from_startup.txt ---")
        print(contents)
        print("-------------------------------")
        if "from startup: OK" not in contents:
            raise AssertionError("startup marker missing in pulled file")


def _print_status(evt) -> None:
    kind = type(evt).__name__
    if kind == "StatusChange":
        print(f"  [status] {evt.status}")
    elif kind == "PodCreated":
        print(f"  [pod]    {evt.pod_id} @ {evt.ip}:{evt.ssh_port}")
    elif kind == "Finished":
        print(f"  [done]   status={evt.status} rc={evt.exit_code} "
              f"cost=${evt.total_cost_usd:.2f}")


if __name__ == "__main__":
    main()
    print("PASS")
    sys.exit(0)
