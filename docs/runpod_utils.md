Runpod runner is a standalone cli and package that defaults to runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04 image but has the option to load custom image from dockerhub

it should recieve imported python packages and package them from the environment into a tar.gz and scp over

this utility should come with a helper utility which wraps runpod sdk and should expose the following methods, 
create pod, select GPU, get pod status, ssh, scp, run_shell_cmd -> should keep track of pid, stdout, stderr, extract_artifacts -> define directory structure to pack up and scp back, terminate pod, get cpu, get gpu, get mem, get pod status, restart pod, kill pod, get_pod_id, 

must provide an experiment_id, if not then a randome 3 word fraise will be selected

### 6.1 Environment (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `RUNPOD_API_KEY` | *(required)* | RunPod REST API token |
| `RUNPOD_GPU_TYPE` | `NVIDIA GeForce RTX 4090` | GPU type ID |
| `RUNPOD_IMAGE` | `runpod/pytorch:2.1.0-py3.10-cuda11.8.0-devel-ubuntu22.04` | Container image |
| `RUNPOD_VOLUME_SIZE` | `20` | Persistent volume GB |
| `RUNPOD_CONTAINER_DISK` | `10` | Scratch disk GB |
| `RUNPOD_CLOUD_TYPE` | `SECURE` | `SECURE` \| `COMMUNITY` |
| `RUNPOD_SSH_KEY` | `~/.ssh/runpod` | Private key path |

should be able to take an option --run_torch_job that will take modules or  .venv, or requirments.txt, a function, and optional artifact (dir structure), 
this should pack up either given modules, .venv, or requirments.txt start up pod and install dependencies, and then run the function and expose stderr, stdout, job_status, cpu, gpu, mem, and status, 

should be able to take option --run_image_job that will take a specific image from dockerhub take modules or  .venv, or requirments.txt, a function, and optional artifact (dir structure), 
this should pack up either given modules, .venv, or requirments.txt start up pod and install dependencies, and then run the function and expose stderr, stdout, job_status, cpu, gpu, mem, and status, 

option --run_torch_batch
will provide a list of torch jobs and have them run one after another, 

option --run_image_batch
will provide a list of image jobs and have them run one after another

UI

the CLI will have a simple progress bar and list of running jobs with status but it will also include a link to the web UI.


the web ui should be streaming on a randomly assigned web socket

that way this maybe run many times and all of the guis will still be alive

please see docs/gui.png for image of ui

gui
there are 4 components
banner
metadata panel
status panel 
detailed_view panel

the banner should have the project name RUNPOD ORchestrator as well as a simple icon that will be provided

on the far right side are global buttons. currently there is only 1, which is kill all, it has a skull icon.

in the metadata panel you have

experiment name
total runs along with status progress bar
project cost which is total cost / whats left in account
job image name

in the status panel you have a table that contains
the following column headers:
id: iterator number
pod_id: given by runpod
run_id: given by this module
status, there should be enum status's with colors

including running, success, failed, waiting, loading, stuck, 

Type of GPU this should come from runpod, 
they have different types

maybe there is a link or onhover to type specifics like how much memory / CPU / GPU ...

then CPU[%], GPU[%], mem[%], cost[$] al shown as a graph over time along side a number and a percentage bar.

Duration[min]

Actions
include stop, start, kill, restart, escelate

actions should be icons with onHover description

the detailed view only appears after a line or run has been selected, and it changes based on which line is selected.

the detailed view has 4 tabs

stdout, stderror, metadata and artifacts

stdout is following and shows from bottom, streaming, 

so does the stderror

the metadata is a json, this may or may not be provided as an argument.

and artifacts are downloadable 



### 9.1 Encoding care

Training logs include Δ, ∞, tqdm block chars. On Windows `cp1252` would
explode the child's `print`. Mitigations (already in place):

- Remote side: `export PYTHONIOENCODING=utf-8 LC_ALL=C.UTF-8 LANG=C.UTF-8`
  before running the Python command.
- Local side: `PYTHONIOENCODING=utf-8`, `PYTHONUTF8=1`, and
  `encoding="utf-8"` on every `subprocess.run`/`Popen`.

## Artifacts

the cli supports artifacts which is essentially just a directory structure that will be packed up into a tar.gz and returned, 

they will be saved in local artifacts directory in the following schema

artifacts/runs/experiment_id/run_id/ ... artifacts

tech stack

Summary of the "Stack"

click or typer for cli
textual: For the entire UI dashboard.

runpod-python: The official SDK.

fabric: For the SCP/SSH artifact transport.

The Tech Stack

