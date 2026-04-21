"""E2E 02 — locally-built package + installed-module-by-name + 3 file uploads.

Builds a tiny package ``test_project`` on the fly (source tree, not a wheel
– the orchestrator just copies it into the bundle) and also references an
installed package by its **import name** (``dotenv``). The orchestrator's
``packaging.resolve_module`` finds its on-disk source via ``importlib``
and bundles it too.

Three ad-hoc files are uploaded to ``/workspace/data/`` via ``RunSpec.uploads``.
The remote command imports the local package + the by-name module, reads
the uploaded files, concatenates everything, writes ``out.txt``, and we
pull it back.
"""
from __future__ import annotations

import sys
import tempfile
import textwrap
from pathlib import Path

from runpod_runner import RunSpec, load_config, run
from runpod_runner.packaging import resolve_module


def _build_test_project(parent: Path) -> Path:
    pkg = parent / "test_project"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(
        textwrap.dedent(
            """
            __version__ = "0.0.1"

            def greet(who: str) -> str:
                return f"hello {who}, signed test_project v{__version__}"
            """
        ).lstrip(),
        encoding="utf-8",
    )
    return pkg


def main() -> None:
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)

        # 1) locally-built package
        test_project = _build_test_project(tdir)

        # 2) installed package by name; dotenv is already a dep of runpod_runner
        dotenv_pkg = resolve_module("dotenv")
        print(f"  resolved dotenv -> {dotenv_pkg}")

        # 3) three ad-hoc files to upload
        up_dir = tdir / "uploads"
        up_dir.mkdir()
        for i, word in enumerate(["one", "two", "three"], start=1):
            (up_dir / f"u{i}.txt").write_text(f"upload-{i}: {word}\n", encoding="utf-8")

        uploads = [
            (up_dir / "u1.txt", "/workspace/data/u1.txt"),
            (up_dir / "u2.txt", "/workspace/data/u2.txt"),
            (up_dir / "u3.txt", "/workspace/data/u3.txt"),
        ]

        # 4) the runner script uploaded as a standalone file (avoids any
        # multi-line python -c escaping issues over PTY-enabled ssh)
        runner_py = tdir / "runner.py"
        runner_py.write_text(
            textwrap.dedent(
                """
                import os, sys
                import test_project
                import dotenv

                parts = [test_project.greet('runpod')]
                parts.append('dotenv.__name__=' + dotenv.__name__)
                for name in ('u1.txt', 'u2.txt', 'u3.txt'):
                    with open(os.path.join('/workspace/data', name)) as f:
                        parts.append(f.read().strip())
                result = '\\n'.join(parts)
                with open('/workspace/job/out.txt', 'w') as f:
                    f.write(result)
                print(result)
                """
            ).lstrip(),
            encoding="utf-8",
        )
        uploads.append((runner_py, "/workspace/job/runner.py"))

        out_local = tdir / "pulled" / "out.txt"
        remote_out = "/workspace/job/out.txt"
        cmd = "python /workspace/job/runner.py"

        spec = RunSpec(
            cmd=cmd,
            name="e2e-02-package",
            modules=[test_project, dotenv_pkg],
            uploads=uploads,
            pulls=[(remote_out, out_local)],
            artifacts_dir=Path(__file__).resolve().parent / "artifacts",
        )

        cfg = load_config()
        result = run(spec, config=cfg, on_event=_print_status)
        if result.status != "success":
            raise RuntimeError(f"run status={result.status} rc={result.exit_code}")

        if not out_local.exists():
            # Show pod stdout for diagnosis
            pod_stdout = result.run_dir / "pod_stdout.log"
            pod_stderr = result.run_dir / "pod_stderr.log"
            for p in (pod_stdout, pod_stderr):
                if p.exists():
                    print(f"--- {p.name} ---")
                    print(p.read_text(encoding="utf-8", errors="replace"))
            raise AssertionError(f"expected pulled file missing: {out_local}")

        contents = out_local.read_text(encoding="utf-8")
        print("--- pulled out.txt ---")
        print(contents)
        print("----------------------")
        for needle in ("hello runpod", "signed test_project", "dotenv", "upload-1", "upload-2", "upload-3"):
            if needle not in contents:
                raise AssertionError(f"missing {needle!r} in pulled file")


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
