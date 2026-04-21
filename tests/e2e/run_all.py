"""Run all E2E tests sequentially and print a summary.

Usage:
    pixi run E2E
    pixi run E2E --only 01 03
"""
from __future__ import annotations

import argparse
import importlib
import sys
import time
import traceback
from pathlib import Path


TESTS: list[tuple[str, str, str]] = [
    ("01", "test_01_modules_upload_pull",
     "default image + 3 local modules + requirements.txt + write/pull"),
    ("02", "test_02_packaged_module",
     "default image + local package + installed-by-name + 3 file uploads"),
    ("03", "test_03_forwarded_env",
     "default image + bash-sourced env vars forwarded to pod"),
    ("04", "test_04_startup_script",
     "default image + startup.sh writing a file pulled to local"),
    ("05", "test_05_alt_image",
     "alternative image + transformers + tiny LLM generation"),
]


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the runpod_runner E2E suite.")
    ap.add_argument(
        "--only", nargs="*", metavar="ID",
        help="run only these IDs, e.g. --only 01 03",
    )
    args = ap.parse_args()

    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))

    results: list[tuple[str, bool, float, str]] = []
    overall_t0 = time.time()
    for tid, modname, desc in TESTS:
        if args.only and tid not in args.only:
            continue
        banner = "=" * 72
        print(f"\n{banner}\n  E2E {tid}: {desc}\n{banner}")
        t0 = time.time()
        try:
            mod = importlib.import_module(modname)
            mod.main()
            elapsed = time.time() - t0
            print(f"\n  [{tid}] PASS in {elapsed:.1f}s")
            results.append((tid, True, elapsed, ""))
        except Exception as exc:
            elapsed = time.time() - t0
            traceback.print_exc()
            print(f"\n  [{tid}] FAIL after {elapsed:.1f}s: {exc}")
            results.append((tid, False, elapsed, str(exc)))

    total = time.time() - overall_t0
    print("\n" + "=" * 72)
    print(f"  E2E summary ({total:.1f}s total)")
    print("=" * 72)
    passed = sum(1 for _, ok, _, _ in results if ok)
    for tid, ok, t, err in results:
        tag = "PASS" if ok else "FAIL"
        suffix = f"  {err}" if err else ""
        print(f"  [{tid}] {tag}  {t:>6.1f}s{suffix}")
    print(f"  {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
