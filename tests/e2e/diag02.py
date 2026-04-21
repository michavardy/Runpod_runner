"""Diagnostic probe for test 02's rc=255 issue."""
from pathlib import Path
import tempfile, sys
from runpod_runner import RunSpec, load_config, run
from runpod_runner.packaging import resolve_module


def _print(evt):
    kind = type(evt).__name__
    if kind == "StatusChange":
        print(f"  [status] {evt.status}")
    elif kind == "PodCreated":
        print(f"  [pod]    {evt.pod_id} @ {evt.ip}:{evt.ssh_port}")
    elif kind == "Finished":
        print(f"  [done]   status={evt.status} rc={evt.exit_code}")
    elif kind == "LogLine":
        if evt.source in ("stdout", "stderr"):
            print(f"  {evt.source}: {evt.text}")


def main():
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)
        tp = tdir / "test_project"
        tp.mkdir()
        (tp / "__init__.py").write_text("def greet(w):\n    return 'hi ' + w\n")
        dotenv_pkg = resolve_module("dotenv")
        print(f"dotenv -> {dotenv_pkg}")

        # Mimic test_02 exactly: 3 u*.txt uploads + runner.py
        up_dir = tdir / "uploads"
        up_dir.mkdir()
        for i, word in enumerate(["one", "two", "three"], start=1):
            (up_dir / f"u{i}.txt").write_text(f"upload-{i}: {word}\n", encoding="utf-8")

        runner_py = tdir / "runner.py"
        runner_py.write_text(
            "import os, sys, test_project, dotenv\n"
            "print('cwd=', os.getcwd())\n"
            "print('data=', os.listdir('/workspace/data'))\n",
            encoding="utf-8",
        )

        uploads = [
            (up_dir / "u1.txt", "/workspace/data/u1.txt"),
            (up_dir / "u2.txt", "/workspace/data/u2.txt"),
            (up_dir / "u3.txt", "/workspace/data/u3.txt"),
            (runner_py, "/workspace/job/runner.py"),
        ]

        cmd = (
            "set -x && ls -la /workspace/data/ /workspace/job/ && "
            "python /workspace/job/runner.py"
        )
        spec = RunSpec(
            cmd=cmd,
            name="diag02c",
            modules=[tp, dotenv_pkg],
            uploads=uploads,
            pulls=[("/workspace/job/runner.py", tdir / "pulled.py")],
            artifacts_dir=Path("tests/e2e/artifacts"),
        )
        cfg = load_config()
        r = run(spec, config=cfg, on_event=_print)
        print("STATUS:", r.status, "RC:", r.exit_code, "DIR:", r.run_dir)


if __name__ == "__main__":
    sys.exit(main())
