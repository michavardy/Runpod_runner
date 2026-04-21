"""Filter driver environment variables that should be forwarded to the pod."""
from __future__ import annotations

import os
import shlex
from typing import Iterable, Mapping, Tuple


def build_env_exports(
    forward_keys: Iterable[str],
    explicit: Mapping[str, str],
    blocklist: tuple[str, ...],
) -> Tuple[str, int]:
    """Return `export K=V && export K=V && …` and a count of pairs."""
    pairs: dict[str, str] = {}

    def _blocked(key: str) -> bool:
        up = key.upper()
        for b in blocklist:
            b = b.upper()
            if b.endswith("_") and up.startswith(b):
                return True
            if up == b:
                return True
        return False

    for key in forward_keys:
        if _blocked(key):
            continue
        val = os.environ.get(key)
        if val is None:
            continue
        pairs[key] = val

    # Explicit wins over forwarded
    for k, v in explicit.items():
        pairs[k] = v

    if not pairs:
        return "", 0
    parts = [f"export {k}={shlex.quote(v)}" for k, v in pairs.items()]
    return " && ".join(parts), len(pairs)
