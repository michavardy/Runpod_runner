"""Bundle packaging: merge requirements, build wheelhouse, tar up."""
from __future__ import annotations

import importlib.util
import logging
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Iterable, List, Optional

log = logging.getLogger(__name__)


def resolve_module(name_or_path: str | Path) -> Path:
    """Accept either a filesystem path or an importable package name.

    If ``name_or_path`` names an installed package (e.g. ``"dotenv"``), find
    its on-disk source directory via ``importlib`` and return that. Pure
    modules (single .py files) are also supported. Anything else is treated
    as a direct path and must exist.
    """
    p = Path(name_or_path)
    if p.exists():
        return p
    spec = importlib.util.find_spec(str(name_or_path))
    if spec is None:
        raise FileNotFoundError(
            f"module {name_or_path!r} is neither a path nor an importable package"
        )
    # Package with subpaths (most common)
    locs = list(spec.submodule_search_locations or [])
    if locs:
        return Path(locs[0])
    # Single-file module
    if spec.origin and Path(spec.origin).exists():
        return Path(spec.origin)
    raise FileNotFoundError(
        f"module {name_or_path!r} has no resolvable on-disk source"
    )


def build_combined_requirements(
    out: Path, requirements: Optional[Path], modules: List[Path],
) -> Path:
    """Produce a merged requirements.txt at `out`."""
    lines: list[str] = []
    if requirements is not None:
        if not requirements.exists():
            raise FileNotFoundError(requirements)
        lines.extend(
            line.rstrip() for line in requirements.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        )
    for mod in modules:
        # Pull deps from any module that has its own requirements.txt/pyproject
        req = mod / "requirements.txt"
        if req.exists():
            lines.extend(
                line.rstrip() for line in req.read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")
            )
    # dedupe preserving order
    seen = set()
    unique = []
    for ln in lines:
        if ln not in seen:
            seen.add(ln)
            unique.append(ln)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(unique) + "\n", encoding="utf-8")
    return out


def build_wheelhouse(
    requirements: Path,
    out_dir: Path,
    *,
    platform: str = "manylinux_2_28_x86_64",
    python_version: str = "310",
) -> None:
    """Cross-build wheels for the pod's target platform."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "pip", "wheel",
        "-r", str(requirements),
        "-w", str(out_dir),
        "--platform", platform,
        "--python-version", python_version,
        "--only-binary=:all:",
    ]
    log.info("building wheelhouse: %s", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"pip wheel failed: {r.stderr}")


def tar_directory(
    src: Path, out: Path, exclude: Iterable[str] = (),
) -> Path:
    exclude = tuple(exclude)

    def filt(tarinfo: tarfile.TarInfo):
        name = Path(tarinfo.name).name
        if name in exclude:
            return None
        if any(name.endswith(e.lstrip("*")) for e in exclude if e.startswith("*")):
            return None
        return tarinfo

    with tarfile.open(out, "w:gz") as tar:
        # Preserve the top-level directory name (e.g. "bundle") so extraction
        # on the pod produces `{workdir}/bundle/…` instead of dumping loose
        # files into `{workdir}/`.
        tar.add(src, arcname=src.name, filter=filt)
    return out
