# E2E Tests

These are **real** end-to-end tests that provision RunPod pods, upload
files, run jobs, and pull artifacts back. They cost real money (roughly
$0.02–$0.05 per test on a 4090) and take a few minutes to run.

Prerequisites:
- `.env` with a working `RUNPOD_API_KEY` and `RUNPOD_SSH_KEY`
- Matching public key registered on <https://www.runpod.io/console/user/settings>

Run them all:

```bash
pixi run E2E
```

Run a subset:

```bash
pixi run E2E --only 01 03
```

Each test is a self-contained Python script that uses `runpod_runner`
directly (no CLI, no pytest, no classes). The scripts double as living
examples of the library's capabilities.

| ID | Script | Demonstrates |
|----|--------|--------------|
| 01 | `test_01_modules_upload_pull.py` | 3 local Python modules, `requirements.txt`, write → pull |
| 02 | `test_02_packaged_module.py` | Build a local package on the fly + reference an **installed package by import name** + 3 file uploads |
| 03 | `test_03_forwarded_env.py` | Source a bash script locally, forward selected env vars to the pod |
| 04 | `test_04_startup_script.py` | Pre-run `startup.sh` that writes a file; pull it back |
| 05 | `test_05_alt_image.py` | Override the container image; install `transformers`, run a tiny LLM, pull its output |
