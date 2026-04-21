"""E2E 05 — non-default image + tiny LLM generation.

Uses a different (but still SSH-capable) PyTorch image and installs
``transformers`` to run a *tiny* GPT-2 model (``sshleifer/tiny-gpt2``,
~4 MB) on the GPU. The output of a single generation call is written to
a file that we pull back; the pulled text is dumped to stdout so you can
see what the model said.
"""
from __future__ import annotations

import sys
import tempfile
import textwrap
from pathlib import Path

from runpod_runner import RunSpec, load_config, run


ALT_IMAGE = "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"


def main() -> None:
    with tempfile.TemporaryDirectory() as tdir:
        tdir = Path(tdir)

        reqs = tdir / "requirements.txt"
        # Pin transformers below 4.48 because later versions refuse to
        # ``torch.load`` on torch < 2.6 (CVE-2025-32434) and this alt
        # image ships torch 2.4.
        reqs.write_text(
            "transformers>=4.40,<4.48\nhuggingface_hub\n",
            encoding="utf-8",
        )

        out_local = tdir / "pulled" / "llm_out.txt"
        remote_out = "/workspace/job/llm_out.txt"
        cmd_py = textwrap.dedent(
            """
            import json, torch
            from transformers import pipeline
            model = 'sshleifer/tiny-gpt2'
            pipe = pipeline(
                'text-generation',
                model=model,
                device=0 if torch.cuda.is_available() else -1,
            )
            prompt = 'Runpod orchestrator says:'
            result = pipe(prompt, max_new_tokens=20, do_sample=False)
            payload = {
                'model': model,
                'cuda': torch.cuda.is_available(),
                'device_name': torch.cuda.get_device_name(0) if torch.cuda.is_available() else '',
                'prompt': prompt,
                'generated_text': result[0]['generated_text'],
            }
            with open('/workspace/job/llm_out.txt', 'w') as f:
                f.write(json.dumps(payload, indent=2))
            print(json.dumps(payload, indent=2))
            """
        ).strip()
        cmd = f'python -c "{cmd_py}"'

        # Override the image on this RunSpec (takes precedence over .env).
        cfg = load_config(image=ALT_IMAGE)
        print(f"  image: {cfg.image}")

        spec = RunSpec(
            cmd=cmd,
            name="e2e-05-llm",
            requirements=reqs,
            pulls=[(remote_out, out_local)],
            artifacts_dir=tdir / "artifacts",
            timeout_ready_s=900,  # transformers install + model download takes a bit
        )

        result = run(spec, config=cfg, on_event=_print_status)
        if result.status != "success":
            raise RuntimeError(f"run status={result.status} rc={result.exit_code}")

        contents = out_local.read_text(encoding="utf-8")
        print("--- pulled llm_out.txt ---")
        print(contents)
        print("--------------------------")
        if "generated_text" not in contents:
            raise AssertionError("llm output missing")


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
