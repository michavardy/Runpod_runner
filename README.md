# Runpod Orchestrator

Provision short-lived GPU pods on RunPod, run a job, stream telemetry back,
tear the pod down. Minimal CLI + web dashboard.

## Quick start

```bash
pixi install          # Python 3.11, Node 20+, uv, openssh
pixi run build-ui     # build React frontend
pixi run runner gpu-check
```

## Configuration

### `.env`

```env
RUNPOD_API_KEY=rpa_…
RUNPOD_SSH_KEY=~/.ssh/runpod          # private key path; tilde expanded
RUNPOD_GPU_TYPE=NVIDIA GeForce RTX 4090
RUNPOD_IMAGE=runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04
RUNPOD_VOLUME_SIZE=20
RUNPOD_CONTAINER_DISK=10
RUNPOD_CLOUD_TYPE=SECURE
```

The matching public key (`runpod.pub`) must be registered at
<https://www.runpod.io/console/user/settings>.

### `pixi run runner run` flags

| Flag | Purpose |
|------|---------|
| `--cmd "…"` | Remote command (required) |
| `--requirements path` | `pip install -r` before running |
| `--module path-or-name` (repeatable) | Ship a local dir or importable package |
| `--upload LOCAL:REMOTE` (repeatable) | Push extra files |
| `--pull REMOTE:LOCAL` (repeatable) | Download results |
| `--forward-env NAME` (repeatable) | Re-export local env var onto the pod |
| `--env KEY=VALUE` (repeatable) | Inline env var on the pod |
| `--startup-script path` | Bash script run before `--cmd` |
| `--image`, `--gpu-type`, `--ssh-key` | Override `.env` defaults |
| `--keep-alive` | Don't terminate the pod after the run |
| `--budget N` | Cost cap in USD |
| `--web-ui/--no-web-ui`, `--web-ui-port N` | Dashboard control |

### Order of operations on the pod

1. `loading` — create pod
2. `packaging` *(local)* — merge requirements, build wheelhouse, tar bundle
3. `uploading` — scp bundle + `--upload` files
4. `installing` — pip install + optional `startup.sh` (skipped if no reqs)
5. `running` — `cd /workspace/job && <env exports> && <cmd>`
6. `downloading` — tar+scp `--pull` results
7. Terminate pod (unless `--keep-alive`)

## Examples

### Example 1: cmd + requirements + module + pull

```bash
mkdir -p /tmp/e2e01/mod_alpha
echo 'def hello(): return "hello from alpha"' > /tmp/e2e01/mod_alpha/__init__.py
echo 'six>=1.16' > /tmp/e2e01/requirements.txt

pixi run runner run \
  --cmd "python -c 'import mod_alpha, six; open(\"/workspace/job/hello.txt\",\"w\").write(mod_alpha.hello()+\"\\n\"+six.__version__)'" \
  --requirements /tmp/e2e01/requirements.txt \
  --module /tmp/e2e01/mod_alpha \
  --pull /workspace/job/hello.txt:/tmp/e2e01/hello.txt
```

### Example 2: module by import name + multiple uploads

```bash
mkdir -p /tmp/e2e02
echo 'one'   > /tmp/e2e02/u1.txt
echo 'two'   > /tmp/e2e02/u2.txt
echo 'three' > /tmp/e2e02/u3.txt

pixi run runner run \
  --cmd "python -c 'import dotenv; open(\"/workspace/job/out.txt\",\"w\").write(\"dotenv=\"+dotenv.__name__+\"\\nu1=\"+open(\"/workspace/job/u1.txt\").read().strip()+\"\\nu2=\"+open(\"/workspace/job/u2.txt\").read().strip()+\"\\nu3=\"+open(\"/workspace/job/u3.txt\").read().strip())'" \
  --module dotenv \
  --upload /tmp/e2e02/u1.txt:/workspace/job/u1.txt \
  --upload /tmp/e2e02/u2.txt:/workspace/job/u2.txt \
  --upload /tmp/e2e02/u3.txt:/workspace/job/u3.txt \
  --pull /workspace/job/out.txt:/tmp/e2e02/out.txt
```

### Example 3: forward env vars from a locally-sourced `env.sh`

```bash
mkdir -p /tmp/e2e03
cat > /tmp/e2e03/env.sh <<'EOF'
export FOO="bar-from-local-shell"
export GREETING="hello runpod"
export PROJECT="e2e-03"
EOF

set -a && source /tmp/e2e03/env.sh && set +a

pixi run runner run \
  --cmd "bash -c 'printf \"FOO=%s\\nGREETING=%s\\nPROJECT=%s\\n\" \"\$FOO\" \"\$GREETING\" \"\$PROJECT\" > /workspace/job/env.txt'" \
  --forward-env FOO --forward-env GREETING --forward-env PROJECT \
  --pull /workspace/job/env.txt:/tmp/e2e03/env.txt
```

### Example 4: startup script

```bash
mkdir -p /tmp/e2e04
cat > /tmp/e2e04/startup.sh <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
mkdir -p /workspace/job
cat > /workspace/job/from_startup.txt <<INNER
from startup: OK
host=$(hostname)
cuda_devices=${CUDA_VISIBLE_DEVICES:-unset}
INNER
echo "[startup] wrote /workspace/job/from_startup.txt"
EOF

pixi run runner run \
  --cmd "cat /workspace/job/from_startup.txt" \
  --startup-script /tmp/e2e04/startup.sh \
  --pull /workspace/job/from_startup.txt:/tmp/e2e04/from_startup.txt
```

### Example 5: alternative image + tiny LLM generation

```bash
mkdir -p /tmp/e2e05
cat > /tmp/e2e05/requirements.txt <<'EOF'
transformers>=4.40,<4.48
huggingface_hub
EOF

pixi run runner run \
  --image runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04 \
  --requirements /tmp/e2e05/requirements.txt \
  --cmd "python -c 'import json, torch; from transformers import pipeline; p = pipeline(\"text-generation\", model=\"sshleifer/tiny-gpt2\", device=0 if torch.cuda.is_available() else -1); r = p(\"Runpod orchestrator says:\", max_new_tokens=20, do_sample=False); open(\"/workspace/job/llm_out.txt\",\"w\").write(json.dumps({\"cuda\": torch.cuda.is_available(), \"generated_text\": r[0][\"generated_text\"]}, indent=2))'" \
  --pull /workspace/job/llm_out.txt:/tmp/e2e05/llm_out.txt
```

### Example 6: batch manifest (`run-torch-batch`)

```json
[
  {
    "cmd": "python -m mypkg.train --model hmm --num_states 50",
    "name": "hmm-50",
    "requirements": "requirements.txt",
    "modules": ["mypkg", "shared_utils"],
    "metadata": {"sweep": "num_states", "value": 50}
  },
  {
    "cmd": "python -m mypkg.train --model hmm --num_states 100",
    "name": "hmm-100",
    "requirements": "requirements.txt",
    "modules": ["mypkg", "shared_utils"]
  }
]
```

```bash
pixi run runner run-torch-batch sweep.json --max-concurrency 4
```

### Example 7: Python API

```python
from pathlib import Path
from runpod_runner import RunSpec, load_config, run

result = run(
    RunSpec(
        cmd="python -m mypkg.train",
        requirements=Path("requirements.txt"),
        modules=[Path("mypkg")],
        pulls=[("/workspace/job/metrics.json", Path("./metrics.json"))],
        forward_env=["WANDB_API_KEY"],
        env={"EPOCHS": "3"},
    ),
    config=load_config(),
)
print(result.status, result.exit_code, result.total_cost_usd)
```
