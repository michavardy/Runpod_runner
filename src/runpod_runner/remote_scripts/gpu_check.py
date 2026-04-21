#!/usr/bin/env python3
"""Pod-side GPU smoke test. Shipped in the bundle and invoked by `gpu-check`."""
from __future__ import annotations

import json
import subprocess
import sys


def main() -> int:
    report: dict[str, object] = {"python": sys.version}
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30,
        )
        report["nvidia_smi_rc"] = r.returncode
        report["nvidia_smi_out"] = r.stdout.strip()
    except Exception as e:
        report["nvidia_smi_error"] = str(e)

    try:
        import torch  # type: ignore
        report["torch_version"] = torch.__version__
        report["cuda_available"] = torch.cuda.is_available()
        if torch.cuda.is_available():
            report["device_count"] = torch.cuda.device_count()
            report["device_name"] = torch.cuda.get_device_name(0)
    except Exception as e:
        report["torch_error"] = str(e)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
