"""E2E 03 — source a bash env file locally, forward env vars to the pod.

Writes a local ``env.sh`` with a couple of exports, sources it via
``bash -c 'source env.sh && env'`` to collect the resulting vars into
Python's environment, then uses ``RunSpec.forward_env`` to push those
names to the pod. The remote command prints ``$FOO`` / ``$GREETING`` /
``$PROJECT`` into a file; we pull the file and verify its contents.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from runpod_runner import RunSpec, load_config, run


def _source_into_environ(env_sh: Path) -> list[str]:
    """Run ``bash -c 'source env.sh && env'`` and merge into os.environ.

    Returns the list of variable names that were newly set or changed.
    """
    # Git Bash / MSYS / WSL all accept POSIX-style paths. Convert
    # ``C:\Users\...\env.sh`` to ``/c/Users/.../env.sh``.
    p = str(env_sh)
    if len(p) > 2 and p[1] == ":":
        posix_path = f"/{p[0].lower()}{p[2:].replace(chr(92), '/')}"
    else:
        posix_path = p.replace("\\", "/")

    before = dict(os.environ)
    # On Windows, bare ``bash`` may resolve to WSL's launcher
    # (``C:\\Windows\\System32\\bash.exe``) via App Execution Aliases,
    # which fails if no WSL distro is installed. Prefer Git Bash
    # explicitly when available.
    bash = shutil.which("bash") or "bash"
    if sys.platform == "win32":
        for cand in (
            r"C:\Program Files\Git\usr\bin\bash.exe",
            r"C:\Program Files\Git\bin\bash.exe",
        ):
            if Path(cand).exists():
                bash = cand
                break
    proc = subprocess.run(
        [bash, "-c", f"set -a && source '{posix_path}' && env"],
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"bash source failed rc={proc.returncode}\n"
            f"bash={bash}\npath={posix_path}\n"
            f"stdout={proc.stdout}\nstderr={proc.stderr}"
        )
    out = proc.stdout
    # Bash adds/overrides a lot of plumbing vars (PATH in POSIX form,
    # PWD, SHLVL, OLDPWD, _ , HOME, etc.) that would break subsequent
    # Windows subprocess calls if merged into os.environ. Ignore them
    # and only keep vars that didn't exist in the parent environment
    # at all — i.e. genuinely defined by the sourced script.
    shell_plumbing = {
        "PATH", "PWD", "OLDPWD", "SHLVL", "_", "HOME", "SHELL",
        "IFS", "PS1", "PS2", "PS4", "BASH", "BASH_VERSION",
        "BASH_VERSINFO", "HOSTNAME", "HOSTTYPE", "MACHTYPE",
        "OSTYPE", "TERM", "PIPESTATUS", "UID", "EUID", "GROUPS",
        "DIRSTACK", "RANDOM", "SECONDS", "LINENO", "PPID",
        "COMP_WORDBREAKS", "EXECIGNORE", "TMPDIR", "TMP", "TEMP",
    }
    names: list[str] = []
    for line in out.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k in shell_plumbing:
            continue
        if k in before:
            continue  # don't overwrite pre-existing vars
        os.environ[k] = v
        names.append(k)
    return names


def main() -> None:
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)

        env_sh = tdir / "env.sh"
        env_sh.write_text(
            'export FOO="bar-from-local-shell"\n'
            'export GREETING="hello runpod"\n'
            'export PROJECT="e2e-03"\n',
            encoding="utf-8",
        )

        # Source locally; collect the names to forward.
        new_vars = _source_into_environ(env_sh)
        targets = [n for n in ("FOO", "GREETING", "PROJECT") if n in new_vars]
        if set(targets) != {"FOO", "GREETING", "PROJECT"}:
            raise AssertionError(f"failed to source env.sh; got {new_vars}")
        print(f"  sourced: {targets}")

        out_local = tdir / "pulled" / "env.txt"
        remote_out = "/workspace/job/env.txt"
        # Use shell to dereference the vars that got forwarded.
        cmd = (
            'bash -c "printf \'FOO=%s\\nGREETING=%s\\nPROJECT=%s\\n\' '
            '\\"$FOO\\" \\"$GREETING\\" \\"$PROJECT\\" '
            f'> {remote_out}"'
        )

        spec = RunSpec(
            cmd=cmd,
            name="e2e-03-forward-env",
            forward_env=targets,
            pulls=[(remote_out, out_local)],
            artifacts_dir=tdir / "artifacts",
        )

        cfg = load_config()
        result = run(spec, config=cfg, on_event=_print_status)
        if result.status != "success":
            raise RuntimeError(f"run status={result.status} rc={result.exit_code}")

        contents = out_local.read_text(encoding="utf-8")
        print("--- pulled env.txt ---")
        print(contents)
        print("----------------------")
        for needle in ("FOO=bar-from-local-shell", "GREETING=hello runpod", "PROJECT=e2e-03"):
            if needle not in contents:
                raise AssertionError(f"missing {needle!r} in pulled env.txt")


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
