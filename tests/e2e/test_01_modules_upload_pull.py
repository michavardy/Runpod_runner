"""E2E 01 — 3 local Python modules, requirements.txt, write remotely, pull back.

Creates three fake packages (``mod_alpha``, ``mod_bravo``, ``mod_charlie``)
under a tempdir, each exposing a ``hello()`` function. Uploads them via
``RunSpec.modules`` together with a tiny requirements.txt that installs a
pure-python dep (``six``). The remote command imports all three modules,
verifies ``six`` works, and writes a summary to a file that we pull back.
"""
from __future__ import annotations

import sys
import tempfile
import textwrap
from pathlib import Path

from runpod_runner import RunSpec, load_config, run


def _write_module(parent: Path, name: str, text: str) -> Path:
    d = parent / name
    d.mkdir()
    (d / "__init__.py").write_text(
        f'def hello():\n    return {text!r}\n', encoding="utf-8",
    )
    return d


def main() -> None:
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)

        # 1) three fake local packages
        mod_alpha = _write_module(tdir, "mod_alpha", "hello from alpha")
        mod_bravo = _write_module(tdir, "mod_bravo", "hello from bravo")
        mod_charlie = _write_module(tdir, "mod_charlie", "hello from charlie")

        # 2) a requirements.txt pulling in one pure-python package
        reqs = tdir / "requirements.txt"
        reqs.write_text("six>=1.16\n", encoding="utf-8")

        # 3) the local directory where we want the pulled file to land
        out_local = tdir / "pulled" / "hello.txt"

        remote_out = "/workspace/job/hello.txt"
        cmd_py = textwrap.dedent(
            """
            import mod_alpha, mod_bravo, mod_charlie, six
            msg = '\\n'.join([
                mod_alpha.hello(),
                mod_bravo.hello(),
                mod_charlie.hello(),
                'six.__version__=' + six.__version__,
            ])
            with open('/workspace/job/hello.txt', 'w') as f:
                f.write(msg)
            print(msg)
            """
        ).strip()
        cmd = f'python -c "{cmd_py}"'

        spec = RunSpec(
            cmd=cmd,
            name="e2e-01-modules",
            requirements=reqs,
            modules=[mod_alpha, mod_bravo, mod_charlie],
            pulls=[(remote_out, out_local)],
            artifacts_dir=tdir / "artifacts",
        )

        cfg = load_config()
        result = run(spec, config=cfg, on_event=_print_status)
        if result.status != "success":
            raise RuntimeError(f"run status={result.status} rc={result.exit_code}")

        if not out_local.exists():
            raise AssertionError(f"expected pulled file missing: {out_local}")

        contents = out_local.read_text(encoding="utf-8")
        print("--- pulled hello.txt ---")
        print(contents)
        print("------------------------")

        for needle in ("alpha", "bravo", "charlie", "six.__version__="):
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
