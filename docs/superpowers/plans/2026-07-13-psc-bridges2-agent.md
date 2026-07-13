# PSC Bridges-2 Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Claude Code + Codex MCP plugin for the PSC Bridges-2 supercomputer that submits/monitors Slurm jobs, manages files, and searches a built-in Bridges-2 guide — by porting the Slurm-native, CPU-first `Hokusai-Agent` and adapting it to Bridges-2's character.

**Architecture:** A Python package `psc_mcp` under `server/` exposes two FastMCP stdio servers (`psc-hpc-mcp`, `psc-docs-mcp`) that execute everything on the Bridges-2 login node over SSH via `remotemanager`. All cluster I/O funnels through `middleware.run_command`/`write_remote_file`. `compute.py` is the only file that speaks the Slurm dialect. Docs search is a committed BM25 index over an original guide. Claude Code and Codex share one plugin payload under `plugins/psc/`.

**Tech Stack:** Python ≥3.10, pydantic, `mcp` (FastMCP), `remotemanager`, `httpx`, `numpy`; `uv` for install; Slurm (`sbatch`/`sacct`/`squeue`/`scancel`/`scontrol`).

**Base repo to copy from:** `~/devel/Tsubame4-agent/Hokusai-Agent` (Slurm, CPU-first). **Do NOT copy from** `~/devel/Tsubame4-agent/server/tsubame_mcp` — that is Grid Engine (qsub/qstat), wrong scheduler.

## Global Constraints

- **Package name:** `psc_mcp` (dir `server/psc_mcp/`). Console scripts: `psc-hpc-mcp`, `psc-docs-mcp`, `psc-doctor`. Distribution name `psc-mcp`.
- **Env var prefix:** `PSC_*` (`PSC_HOST`, `PSC_ACCOUNT`, `PSC_CONFIG`, `PSC_EMBED_API_KEY`, `PSC_DOCS_INDEX`, `PSC_DOCS_SOURCE`, `PSC_CLUSTER_CONFIG`). Keep `RCCS_EMBED_API_KEY` as a shared fallback in `embed_api_key()`.
- **Config file:** `~/.psc/config.json`. Job scripts written under `~/.psc/jobs/` on the cluster.
- **SSH host default:** `bridges2.psc.edu`. `RESOURCE_ID = "bridges2"`.
- **Docs RAG:** **BM25-only** — `EMBED_BASE_URL = ""`, `EMBED_MODEL = ""`; commit `chunks.json`, do **not** commit `embeddings.npy`.
- **Repo URL (packaging):** `git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server`; marketplace add target `TengxiangLii/PSC-Agent`. Use `@main`, never a pinned tag.
- **Character:** heterogeneous, **CPU-first default**. Default partition `RM-shared`, default job = 1 node / 4 cores / no GPU. GPU (`--gpus=<type>:N`) and EM (4 TB) are documented alternate modes.
- **Author/owner in manifests:** `TengxiangLii` (email `eipiequal21@gmail.com`); replace all RIKEN/William Dawson metadata.
- **Never write to stdout** in server code (corrupts MCP stdio); byte-compile must pass before any live step.
- **BM25 fallback prose** (READMEs/skills): docs search uses keyword matching; embeddings are not shipped.

---

## Task 1: Scaffold the package by copying the Hokusai tree

**Files:**
- Create (copy): entire `~/devel/Tsubame4-agent/Hokusai-Agent/` tree into `~/devel/PSC-Agent/`, excluding `.git`, `.venv`, `build/`, `__pycache__`, `*.egg-info`, `data/docs_index/embeddings.npy`, `data/docs_index/chunks.json`, `PORTING.md` (keep a copy — see below).
- Rename: `server/hokusai_mcp/` → `server/psc_mcp/`; `plugins/hokusai/` → `plugins/psc/`; each `plugins/psc/skills/hokusai-*/` → `plugins/psc/skills/psc-*/`.

**Interfaces:**
- Produces: package `psc_mcp` importable; `server/psc_mcp/{config,models,compute,hpc_server,docs_server,doctor,middleware,serving}.py`, `server/psc_mcp/rag/{embed,store,ingest}.py`, `server/psc_mcp/data/`, `server/tests/smoke.py`, `server/run.sh`, `server/pyproject.toml`.

- [ ] **Step 1: Copy the tree (excluding cruft and generated index)**

```bash
cd ~/devel/PSC-Agent
rsync -a --exclude='.git' --exclude='.venv' --exclude='build' \
  --exclude='__pycache__' --exclude='*.egg-info' \
  --exclude='remotemanager.log' \
  --exclude='data/docs_index/' \
  ~/devel/Tsubame4-agent/Hokusai-Agent/ ./
# keep the porting guide for reference under docs/
cp ~/devel/Tsubame4-agent/Hokusai-Agent/PORTING.md docs/PORTING.md 2>/dev/null || true
```

- [ ] **Step 2: Rename the package and plugin directories**

```bash
cd ~/devel/PSC-Agent
git mv server/hokusai_mcp server/psc_mcp 2>/dev/null || mv server/hokusai_mcp server/psc_mcp
mv plugins/hokusai plugins/psc
for d in plugins/psc/skills/hokusai-*; do
  mv "$d" "plugins/psc/skills/psc-$(basename "$d" | sed 's/^hokusai-//')"
done
ls plugins/psc/skills   # expect: psc-configuring psc-demo psc-monitoring-jobs psc-reference psc-submitting-jobs
```

- [ ] **Step 3: Rename intra-package imports and console entry points**

Replace `hokusai_mcp` → `psc_mcp` in every Python file, and `hokusai-hpc`/`hokusai-docs`/`hokusai-doctor` console-script + module refs in `pyproject.toml` and `run.sh`.

```bash
cd ~/devel/PSC-Agent
grep -rl 'hokusai_mcp' server --include='*.py' | xargs sed -i '' 's/hokusai_mcp/psc_mcp/g'
# pyproject: package name, scripts, package-data key
sed -i '' \
  -e 's/name = "hokusai-mcp"/name = "psc-mcp"/' \
  -e 's/hokusai-hpc-mcp = "hokusai_mcp.hpc_server:main"/psc-hpc-mcp = "psc_mcp.hpc_server:main"/' \
  -e 's/hokusai-docs-mcp = "hokusai_mcp.docs_server:main"/psc-docs-mcp = "psc_mcp.docs_server:main"/' \
  -e 's/hokusai-doctor = "hokusai_mcp.doctor:main"/psc-doctor = "psc_mcp.doctor:main"/' \
  -e 's/include = \["hokusai_mcp\*"\]/include = ["psc_mcp*"]/' \
  -e 's/^hokusai_mcp = \[/psc_mcp = [/' \
  server/pyproject.toml
# run.sh references the package name in its import check
sed -i '' 's/hokusai_mcp/psc_mcp/g' server/run.sh
```

Also update the `pyproject.toml` `description` line to Bridges-2 (verified in Step 5's grep).

- [ ] **Step 4: Rename the data files (config JSON + guide)**

```bash
cd ~/devel/PSC-Agent/server/psc_mcp/data
mv hokusai_config.json psc_config.json
mv hokusai_guide.md psc_guide.md   # content replaced in Task 6/8
```

- [ ] **Step 5: Verify no stray `hokusai` identifiers remain in code paths**

```bash
cd ~/devel/PSC-Agent
grep -rn 'hokusai_mcp' server --include='*.py'   # expect: no output
grep -n 'hokusai' server/pyproject.toml server/run.sh   # expect: no output
python -c "import compileall,sys; sys.exit(0 if compileall.compile_dir('server/psc_mcp', quiet=1) else 1)"
```
Expected: no grep hits; byte-compile exits 0.

- [ ] **Step 6: Commit**

```bash
cd ~/devel/PSC-Agent
git add -A
git commit -m "Scaffold psc_mcp package from Hokusai-Agent Slurm base"
```

---

## Task 2: Adapt `config.py` to Bridges-2

**Files:**
- Modify: `server/psc_mcp/config.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `config.ssh_host() -> str` (default `bridges2.psc.edu`), `config.default_account() -> str | None`, `config.EMBED_BASE_URL=""`, `config.EMBED_MODEL=""`, `config.embed_api_key() -> str`, `config.DOCS_SOURCE` (→ `data/psc_guide.md`), `config.DOCS_SITE_BASE`, `config.load_cluster_config() -> dict` (reads `data/psc_config.json`), `config.CONFIG_PATH` (`~/.psc/config.json`).

- [ ] **Step 1: Replace the module docstring and env/host/account/embedding blocks**

Rewrite `config.py` so every `HOKUSAI_`→`PSC_`, `~/.hokusai/`→`~/.psc/`, `hokusai_mcp`→`psc_mcp`, and:
- `ssh_host()` default `"bridges2.psc.edu"`; docstring: "SSH destination for the Bridges-2 login node (`bridges2.psc.edu`)."
- `default_account()` docstring: "Default Slurm allocation ID (e.g. `abc000000p`) for jobs that omit `--account`. Bridges-2 requires it; override via `PSC_ACCOUNT`."
- Embedding block set to BM25-only (mirroring the Tsubame variant):

```python
# --- Embedding endpoint -----------------------------------------------------
# Bridges-2 ships a BM25-only docs index (no embeddings.npy): there is no
# PSC-reachable shared embedding endpoint. These constants are empty, so docs
# search uses keyword matching. To enable semantic search, set them to a
# reachable endpoint + model and rebuild the index with
# `python -m psc_mcp.rag.ingest` (a committed embeddings.npy is tied to the
# exact model, so the model must not change between ingest and query time).

EMBED_BASE_URL = ""
EMBED_MODEL = ""
```
- `embed_api_key()` resolves `PSC_EMBED_API_KEY` → `RCCS_EMBED_API_KEY` → `embedding.api_key`.
- `_bundled_data_dir()` uses `resources.files("psc_mcp")`.
- `DOCS_SOURCE` default `_DATA_DIR / "psc_guide.md"`; `DOCS_SITE_BASE = "https://www.psc.edu/resources/bridges-2/user-guide/"`.
- `load_cluster_config()` reads `_DATA_DIR / "psc_config.json"` (env `PSC_CLUSTER_CONFIG`).

- [ ] **Step 2: Verify**

```bash
cd ~/devel/PSC-Agent/server
grep -n 'HOKUSAI\|hokusai' psc_mcp/config.py   # expect: no output
python -c "from psc_mcp import config; assert config.ssh_host()=='bridges2.psc.edu'; assert config.EMBED_BASE_URL==''; assert str(config.CONFIG_PATH).endswith('.psc/config.json'); print('ok')"
```
Expected: no grep hits; prints `ok`. (Run from `server/`, or `PYTHONPATH=server`.)

- [ ] **Step 3: Commit**

```bash
git add server/psc_mcp/config.py && git commit -m "Adapt config.py to Bridges-2 (PSC_* env, bridges2.psc.edu, BM25)"
```

---

## Task 3: Adapt `models.py` defaults and the GPU field

**Files:**
- Modify: `server/psc_mcp/models.py`

**Interfaces:**
- Consumes: `config` (none directly).
- Produces: `JobState`, `map_slurm_state(native) -> JobState` (unchanged), `ResourceSpec` with new field `gpu_type: str | None`, `JobAttributes.queue_name` default `"RM-shared"`, `JobSpec.name` default `"psc-job"`, `Container`, `Job`, `JobStatus`.

Keep the Slurm state map and `map_slurm_state` exactly as in the base. Only change the module docstring, the `ResourceSpec`/`JobAttributes`/`JobSpec` defaults and docstrings, and add `gpu_type`.

- [ ] **Step 1: Update the module docstring** to describe Bridges-2:

```python
"""...
PSC Bridges-2 is a heterogeneous, CPU-first Slurm cluster. The bulk of work runs
on the Regular Memory nodes (128-core AMD EPYC 7742, 256 GB) via the RM /
RM-shared partitions; RM-shared (fractional-node) is the recommended default.
GPU partitions (H100-80, L40S-48, V100-32, V100-16) and Extreme Memory (4 TB EM)
nodes are first-class alternate modes. States map from sacct.
"""
```

- [ ] **Step 2: Add `gpu_type` and reframe `ResourceSpec` for CPU-first**

Add `gpu_type` after `gpus`; keep every other field. Change the class docstring to lead with CPU terms and document the type-qualified GPU flag:

```python
    gpus: int | None = Field(None, description="Total GPUs for the job (maps to --gpus=<type>:N). GPU/GPU-shared partitions only.")
    gpu_type: str | None = Field(None, description="Bridges-2 GPU type qualifying --gpus: one of h100-80, l40s-48, v100-32, v100-16. Required when gpus is set on Bridges-2.")
```

- [ ] **Step 3: Set Bridges-2 defaults in `JobAttributes`**

```python
    duration: int | str = Field(3600, description="Wall time as integer seconds or HH:MM:SS / D-HH:MM:SS string (Bridges-2 default 1h; RM/GPU max 48h, EM max 120h)")
    queue_name: str = Field("RM-shared", description="Slurm partition: RM, RM-shared (default), RM-512, EM, GPU, GPU-shared")
    account: str | None = Field(None, description="Slurm allocation ID to charge (e.g. abc000000p); required by Bridges-2 — falls back to the config default")
```

- [ ] **Step 4: Rename the default job name** in `JobSpec`: `name: str = "psc-job"`. Update the `Container` docstring to say Singularity on Bridges-2.

- [ ] **Step 5: Verify defaults and GPU field**

```bash
cd ~/devel/PSC-Agent/server
python -c "from psc_mcp.models import JobSpec, ResourceSpec, JobAttributes; s=JobSpec(executable='hostname'); assert s.attributes.queue_name=='RM-shared'; assert s.resources.gpus is None; assert 'gpu_type' in ResourceSpec.model_fields; assert s.name=='psc-job'; print('ok')"
```
Expected: prints `ok`.

- [ ] **Step 6: Commit**

```bash
git add server/psc_mcp/models.py && git commit -m "models.py: RM-shared default, gpu_type field, CPU-first framing"
```

---

## Task 4: Adapt `compute.py` — type-qualified GPU flag + script dir (with tests)

**Files:**
- Modify: `server/psc_mcp/compute.py`
- Test: `server/tests/test_render.py` (new)

**Interfaces:**
- Consumes: `config.default_account()`, `models.JobSpec`, `middleware.{run_command,write_remote_file}`, `map_slurm_state`.
- Produces: `render_script(spec) -> str`, `submit(spec) -> {job_id, script_path}`, `get_statuses(ids) -> list[Job]`, `get_recent_statuses(since) -> list[Job]`, `cancel(job_id) -> Job|str`. Signatures unchanged from base.

The base `compute.py` is already correct Slurm for `sacct`/`squeue`/`scancel`/`sbatch --parsable`. Only two things change: the GPU flag becomes type-qualified, and the script directory becomes `~/.psc/jobs/`.

- [ ] **Step 1: Write the failing render test**

```python
# server/tests/test_render.py
from psc_mcp.models import JobSpec, ResourceSpec, JobAttributes
from psc_mcp import compute


def test_default_cpu_job_targets_rm_shared_no_gpu():
    script = compute.render_script(JobSpec(executable="hostname"))
    assert "#SBATCH --partition=RM-shared" in script
    assert "--gpus" not in script


def test_gpu_job_emits_type_qualified_flag():
    spec = JobSpec(
        executable="python train.py",
        resources=ResourceSpec(gpus=2, gpu_type="v100-32"),
        attributes=JobAttributes(queue_name="GPU-shared"),
    )
    script = compute.render_script(spec)
    assert "#SBATCH --gpus=v100-32:2" in script


def test_gpu_without_type_falls_back_to_plain_count():
    spec = JobSpec(executable="a.out", resources=ResourceSpec(gpus=1))
    assert "#SBATCH --gpus=1" in compute.render_script(spec)


def test_account_fallback_injected(monkeypatch):
    monkeypatch.setattr(compute.config, "default_account", lambda: "abc000000p")
    script = compute.render_script(JobSpec(executable="hostname"))
    assert "#SBATCH --account=abc000000p" in script
```

- [ ] **Step 2: Run to verify failure**

```bash
cd ~/devel/PSC-Agent/server && python -m pytest tests/test_render.py -q
```
Expected: FAIL — `test_gpu_job_emits_type_qualified_flag` (base emits `--gpus=2`, not `--gpus=v100-32:2`).

- [ ] **Step 3: Implement the type-qualified GPU flag**

Replace the GPU block in `render_script`:

```python
    # GPUs are optional (GPU / GPU-shared partitions). `gpus` (→ --gpus) takes
    # precedence over the PSI/J gpu_cores_per_process. Bridges-2 qualifies the
    # request by type: --gpus=<type>:N (batch); emit plain --gpus=N if untyped.
    gpus = res.gpus if res.gpus else res.gpu_cores_per_process
    if gpus:
        flag = f"{res.gpu_type}:{gpus}" if res.gpu_type else str(gpus)
        lines.append(f"#SBATCH --gpus={flag}")
```

- [ ] **Step 4: Point the script directory at `~/.psc/jobs/`**

In `submit()`:

```python
    script_path = write_remote_file(
        f".psc/jobs/{spec.name}-{stamp}.sh", render_script(spec)
    )
```

- [ ] **Step 5: Run tests to verify pass**

```bash
cd ~/devel/PSC-Agent/server && python -m pytest tests/test_render.py -q
```
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add server/psc_mcp/compute.py server/tests/test_render.py
git commit -m "compute.py: type-qualified --gpus flag, ~/.psc/jobs; add render tests"
```

---

## Task 5: Adapt `hpc_server.py` — resource id, facility/status blurbs, account tools

**Files:**
- Modify: `server/psc_mcp/hpc_server.py`

**Interfaces:**
- Consumes: `compute`, `config`, `middleware.{quote_path,run_command,write_remote_file}`, `models`.
- Produces: FastMCP `mcp` named `psc-hpc`; tools `get_facility`, `get_resources`, `get_resource`, `get_projects`, `get_project`, `submit_job`, `get_job_status`, `get_job_statuses`, `update_job`, `cancel_job`, all `fs_*`, `run_command_on_cluster`. `RESOURCE_ID = "bridges2"`.

Filesystem tools are fully generic — leave them unchanged. Change identifiers, docstrings, and the account-tool implementation.

- [ ] **Step 1: Rename server + resource id, update module docstring**

```python
mcp = FastMCP("psc-hpc")
RESOURCE_ID = "bridges2"
```
Module docstring: "MCP server for PSC Bridges-2, modeled on the IRI Facility API. … executed on the Bridges-2 login node over SSH …".

- [ ] **Step 2: Reframe `get_facility` and `_resource_detail` for Bridges-2**

`get_facility` docstring: "Bridges-2 is a heterogeneous, CPU-first system; the RM / RM-shared partitions (128-core AMD EPYC, 256 GB) carry most work, with GPU (H100/L40S/V100) and Extreme-Memory (4 TB) partitions as alternate modes."
`_resource_detail` description string: `"PSC Bridges-2 (AMD EPYC 7742 CPU nodes; heterogeneous with H100/L40S/V100 GPU and 4 TB Extreme-Memory partitions)"`. `sinfo` summary logic is generic — keep it.

- [ ] **Step 3: Rewrite the account tools for Bridges-2's `projects` command**

Bridges-2 lists a user's allocations with the `projects` command (not `sacctmgr`). Replace `_parse_projects`, `get_projects`, and `get_project`. **The exact `projects` output format is verified live in Task 12** — implement a tolerant line parser now and finalize the field slicing then:

```python
def _parse_projects(output: str) -> list[dict]:
    """Parse `projects` output into IRI project dicts.

    Bridges-2's `projects` command prints one block/line per allocation with the
    charge ID (e.g. abc000000p), title, and remaining SUs. Field layout is
    verified live (Task 12); this parser keys on the grant-charge-id token.
    """
    projects = []
    for line in output.splitlines():
        line = line.strip()
        # Grant charge IDs look like 3 letters + digits + trailing 'p'
        import re
        m = re.match(r"^([a-z]{2,}\d{5,}p)\b", line)
        if not m:
            continue
        projects.append({"id": m.group(1), "raw": line})
    return projects


@mcp.tool()
def get_projects() -> list[dict]:
    """List allocations (Slurm accounts) the current user can charge.
    (IRI: GET /account/projects)

    Each project's id is the grant charge ID (e.g. abc000000p) used as
    JobAttributes.account / sbatch --account.
    """
    return _parse_projects(run_command("projects"))


@mcp.tool()
def get_project(project_id: str) -> dict:
    """Get details for a single allocation. (IRI: GET /account/projects/{id})"""
    for p in get_projects():
        if p["id"] == project_id:
            return p
    raise ValueError(f"Project '{project_id}' not found for current user")
```

- [ ] **Step 4: Update `submit_job` / `run_command_on_cluster` docstrings**

`submit_job`: "attributes.queue_name picks the partition (RM-shared default, RM/RM-512 for full CPU nodes, EM for large memory, GPU/GPU-shared for GPUs); attributes.account (an allocation ID like abc000000p) is required and falls back to the configured default; request GPUs with resources.gpus + resources.gpu_type; scripts are kept under ~/.psc/jobs/."
`run_command_on_cluster` examples → Bridges-2: `'module avail'`, `'projects'` (allocation/SU balance), `'du -sh $PROJECT'`.

- [ ] **Step 5: Verify import + tool surface**

```bash
cd ~/devel/PSC-Agent/server
grep -n 'hokusai' psc_mcp/hpc_server.py   # expect: no output
python -c "from psc_mcp.hpc_server import mcp, RESOURCE_ID; assert RESOURCE_ID=='bridges2'; print('ok')"
```
Expected: no grep hits; prints `ok`.

- [ ] **Step 6: Commit**

```bash
git add server/psc_mcp/hpc_server.py
git commit -m "hpc_server.py: bridges2 resource id, Bridges-2 facility blurbs, projects account tools"
```

---

## Task 6: Author `data/psc_config.json` (static facts)

**Files:**
- Modify (replace contents): `server/psc_mcp/data/psc_config.json`

**Interfaces:**
- Produces: JSON consumed verbatim by `get_facility`. Keys mirror the Hokusai schema (`cluster`, `login_host`, `scheduler`, `partitions[]`, `notes[]`, `storage{}`, `modules{}`, `support`) adapted to Bridges-2.

- [ ] **Step 1: Write the config JSON** from the Phase-1 facts (mirror the Hokusai key structure):

```json
{
  "cluster": "PSC Bridges-2",
  "operator": "Pittsburgh Supercomputing Center (PSC)",
  "login_host": "bridges2.psc.edu (data transfer: data.bridges2.psc.edu)",
  "portal": "https://www.psc.edu/resources/bridges-2/user-guide/",
  "scheduler": "Slurm",
  "architecture": "x86_64 (AMD EPYC 7742 CPU; NVIDIA H100/L40S/V100 GPU)",
  "character": "Heterogeneous, CPU-first: RM / RM-shared regular-memory nodes carry the bulk of the work; GPU and Extreme-Memory partitions are first-class alternate modes.",
  "node_types": {
    "RM": {"nodes": 488, "cpu": "2x AMD EPYC 7742 (2.25 GHz), 128 cores/node", "memory_gib": 256, "local_disk": "3.84 TB NVMe", "role": "Regular Memory — primary compute"},
    "RM-512": {"nodes": 16, "cpu": "2x AMD EPYC 7742, 128 cores/node", "memory_gib": 512, "role": "Regular Memory, 512 GB variant"},
    "EM": {"nodes": 4, "cpu": "4x Intel Xeon Platinum 8260M, 96 cores/node", "memory_tib": 4, "role": "Extreme Memory — large-memory jobs (~1 TB per 24 cores)"},
    "GPU-V100-32": {"nodes": 24, "gpu": "8x NVIDIA V100-32GB (SXM2, NVLink)", "cpu": "2x Intel Xeon Gold 6248, 40 cores/node", "memory_gib": 512},
    "GPU-V100-16": {"nodes": 9, "gpu": "8x NVIDIA V100-16GB", "memory_gib": 192},
    "GPU-V100-DGX2": {"nodes": 1, "gpu": "16x NVIDIA V100-32GB (DGX-2)", "memory_gib": 1536},
    "GPU-H100-80": {"nodes": 10, "gpu": "8x NVIDIA H100-80GB", "memory_gib": 2048},
    "GPU-L40S-48": {"nodes": 3, "gpu": "8x NVIDIA L40S-48GB", "memory_gib": 1024}
  },
  "partitions": [
    {"name": "RM",         "default": false, "max_nodes": 64, "cores_per_node": 128, "mem_per_node_gib": 256, "max_time": "48:00:00", "note": "Full regular-memory nodes"},
    {"name": "RM-shared",  "default": true,  "max_nodes": 1,  "max_cores": 64,  "mem_per_core_gib": 2, "max_time": "48:00:00", "note": "Fractional RM node — recommended default; fewer SUs, faster start"},
    {"name": "RM-512",     "default": false, "max_nodes": 2,  "cores_per_node": 128, "mem_per_node_gib": 512, "max_time": "48:00:00"},
    {"name": "EM",         "default": false, "max_nodes": 1,  "cores": "24-96 (multiples of 24)", "mem_per_node_tib": 4, "max_time": "120:00:00", "note": "Extreme Memory; batch only, no interactive"},
    {"name": "GPU",        "default": false, "max_time": "48:00:00", "note": "Full GPU node; request --gpus=<type>:N", "gpu_types": ["v100-32", "v100-16", "h100-80", "l40s-48"]},
    {"name": "GPU-shared", "default": false, "max_time": "48:00:00", "note": "Fractional GPU node", "gpu_types": ["v100-32", "v100-16", "h100-80", "l40s-48"]}
  ],
  "gpu_types": {"v100-16": "NVIDIA V100 16GB", "v100-32": "NVIDIA V100 32GB", "h100-80": "NVIDIA H100 80GB", "l40s-48": "NVIDIA L40S 48GB"},
  "notes": [
    "Bridges-2 is CPU-first by default: RM-shared (fractional regular-memory node, ~2 GB/core) is recommended for most jobs — it charges fewer Service Units (SUs) and starts sooner than whole-node RM.",
    "Jobs are described in CPU terms: --nodes, --ntasks-per-node (MPI ranks), --cpus-per-task (threads), --mem. Set OMP_NUM_THREADS for threaded code.",
    "--account <allocationID> (e.g. abc000000p) is required. Check your allocations and SU balance with the 'projects' command; change the primary allocation with 'change_primary_group'.",
    "GPUs: request with --gpus=<type>:N (batch) where type is one of v100-16, v100-32, h100-80, l40s-48; interactive sessions use interact -p GPU --gres=gpu:<type>:N. 1-8 GPUs per job (16 on the DGX-2).",
    "Extreme Memory (EM) provides up to 4 TB RAM on 96-core nodes (~1 TB per 24 cores), batch only, up to 120h.",
    "Containers use Singularity (singularity exec / singularity pull docker://...).",
    "Modules: 'module avail'; compilers via aocc (AMD), intel, gcc, nvhpc; MPI via Intel MPI / OpenMPI / MVAPICH2."
  ],
  "storage": {
    "home": "$HOME = /jet/home/<username> — 25 GB quota; source code and scripts",
    "project": "$PROJECT (Ocean) = /ocean/projects/<group>/<username> — allocation-dependent quota; 6070 inodes per GB; persistent project storage",
    "local": "$LOCAL — node-local NVMe scratch, deleted at job end; fastest per-job I/O",
    "ramdisk": "$RAMDISK — in-memory workspace on assigned nodes, lost at job end",
    "purge": "Home and Ocean are purged 3 months after the allocation expires",
    "transfer": "Use data.bridges2.psc.edu (DTNs) with rsync/scp/sftp/Globus for large transfers"
  },
  "modules": {
    "aocc": "AMD Optimizing C/C++ Compiler",
    "intel": "Intel oneAPI compilers + MKL + Intel MPI",
    "gcc": "GNU compilers",
    "nvhpc": "NVIDIA HPC SDK (GPU)",
    "openmpi": "Open MPI",
    "mvapich2": "MVAPICH2 MPI"
  },
  "support": "https://www.psc.edu/resources/bridges-2/user-guide/ (help: help@psc.edu)"
}
```

Note: node counts / exact core clocks are from the public guide and may drift — the live `sinfo`/`get_resources` path is the source of truth for current state; flag any Task-12 discrepancies here.

- [ ] **Step 2: Verify it parses and `get_facility` returns it**

```bash
cd ~/devel/PSC-Agent/server
python -c "import json; json.load(open('psc_mcp/data/psc_config.json')); print('json ok')"
python -c "from psc_mcp import config; c=config.load_cluster_config(); assert c['scheduler']=='Slurm'; assert any(p.get('default') for p in c['partitions']); print('ok')"
```
Expected: `json ok` then `ok`.

- [ ] **Step 3: Commit**

```bash
git add server/psc_mcp/data/psc_config.json && git commit -m "Author Bridges-2 static facility config"
```

---

## Task 7: Re-decide IRI coverage in `IRI_CHECKLIST.md`

**Files:**
- Modify: `IRI_CHECKLIST.md`

- [ ] **Step 1: Fetch the reference spec (git-ignored) for row-by-row checking**

```bash
cd ~/devel/PSC-Agent && curl -s https://api.alcf.anl.gov/openapi.json -o openapi.json
grep -q 'openapi.json' .gitignore || echo 'openapi.json' >> .gitignore
```

- [ ] **Step 2: Rewrite the checklist header and verdicts for Bridges-2**

Change "HBW2" → "Bridges-2" throughout, `~/.hokusai/`→`~/.psc/`, `hokusai`→`bridges2`. Re-decide the account rows explicitly:
- `GET /account/projects` → ✅ **implemented via the `projects` command** (note: source HBW2 used `sacctmgr`; Bridges-2 uses `projects`).
- `GET .../project_allocations`, `.../user_allocations` → **🔜 planned**: Bridges-2's `projects` output includes remaining SUs per allocation → implementable; verify the exact columns live (Task 12) before writing the parser.
- Everything else (facility, status via `sinfo`, compute, filesystem) keeps the ✅ verdicts — the Slurm/POSIX commands are identical. Update the deviations table to add `gpu_type` (Bridges-2 extension: qualifies `--gpus=<type>:N`).

- [ ] **Step 3: Commit**

```bash
git add IRI_CHECKLIST.md .gitignore && git commit -m "Re-decide IRI coverage for Bridges-2 (projects command; gpu_type)"
```

---

## Task 8: Author the Bridges-2 guide and build the BM25 docs index

**Files:**
- Modify (replace contents): `server/psc_mcp/data/psc_guide.md`
- Generate: `server/psc_mcp/data/docs_index/chunks.json`

**Interfaces:**
- Consumes: `config.DOCS_SOURCE`, `config.DOCS_SITE_BASE`, `rag.ingest.chunk_markdown`.
- Produces: committed `chunks.json` (no `embeddings.npy`).

- [ ] **Step 1: Write an original `psc_guide.md`** — facts in our own words, chunked by `##`/`###` headings. Cover, one section each: choosing a partition (RM-shared default; when to use RM / RM-512 / EM / GPU), requesting GPUs by type, storage tiers ($HOME/$PROJECT/$LOCAL/$RAMDISK) and where to put what, allocations & SUs (the `projects` command, `--account`, `change_primary_group`), modules & compilers (aocc/intel/gcc/nvhpc), Singularity containers, data transfer via DTNs, and common failure modes (missing/expired allocation, out of SUs, wrong GPU type, EM walltime, $HOME quota). **Omit** generic HPC/Linux background, full flag references, and anything queryable live (`sinfo`/`projects`/`module avail`/quota). No copied vendor text.

- [ ] **Step 2: Build the BM25 index (no embeddings)**

```bash
cd ~/devel/PSC-Agent/server
python -m psc_mcp.rag.ingest --no-embed
ls psc_mcp/data/docs_index/    # expect: chunks.json only (no embeddings.npy)
python -c "import json; n=len(json.load(open('psc_mcp/data/docs_index/chunks.json'))); assert n>5, n; print(n,'chunks')"
```
Expected: `chunks.json` present, `embeddings.npy` absent, >5 chunks.

- [ ] **Step 3: Verify docs search returns BM25 results**

```bash
cd ~/devel/PSC-Agent/server
python -c "
from psc_mcp.rag.store import DocStore
import psc_mcp.config as c
s=DocStore(c.DOCS_INDEX_DIR)
hits=s.search('how do I request a V100 GPU', top_k=2)
assert hits, 'no hits'
print('method ok:', hits[0].get('breadcrumb'))
"
```
Expected: at least one hit. (If `DocStore`'s API differs, use the same call `docs_server.py` makes — check it first.)

- [ ] **Step 4: Commit**

```bash
git add server/psc_mcp/data/psc_guide.md server/psc_mcp/data/docs_index/chunks.json
git commit -m "Author Bridges-2 guide and build BM25 docs index"
```

---

## Task 9: Reframe the five skills

**Files:**
- Modify: `plugins/psc/skills/psc-configuring/SKILL.md`, `psc-submitting-jobs/SKILL.md`, `psc-monitoring-jobs/SKILL.md`, `psc-reference/SKILL.md`, `psc-demo/SKILL.md`

**Interfaces:**
- Produces: five SKILL.md files with correct frontmatter `name:` matching their directory (`psc-configuring`, etc.).

Do more than string-swap: reframe around the CPU-first default. For each, read the Hokusai original first, then rewrite.

- [ ] **Step 1: `psc-configuring`** — SSH to `bridges2.psc.edu` (key-based; register key on the PSC portal / ACCESS), allocation ID (`abc000000p`), `~/.psc/config.json` shape `{"ssh":{"host":"bridges2.psc.edu"},"account":"abc000000p"}`, `PSC_HOST`/`PSC_ACCOUNT` overrides, and running `psc-doctor`. Note docs search is BM25 (no embedding key needed).

- [ ] **Step 2: `psc-submitting-jobs`** — lead with CPU/MPI+OpenMP on `RM-shared` (`--ntasks-per-node`, `--cpus-per-task`, `module load`), a worked RM-shared JobSpec, then **alternate modes**: GPU (`resources.gpus` + `resources.gpu_type`, `queue_name` GPU/GPU-shared) and EM (large `--mem`, `queue_name` EM), and Singularity container jobs. Common patterns section.

- [ ] **Step 3: `psc-monitoring-jobs`** — polling with `get_job_statuses`, reading `slurm-<id>.out` via `fs_tail` (workdir from meta_data), failure diagnosis: missing/expired allocation or out of SUs (`projects`), wrong/absent GPU type, EM walltime exceeded, `$HOME` 25 GB quota full, module conflicts.

- [ ] **Step 4: `psc-reference`** — partitions table (RM/RM-shared/RM-512/EM/GPU/GPU-shared with limits), GPU types, storage tiers/paths/purge, allocation commands (`projects`, `change_primary_group`), key modules. Point to live tools for current state.

- [ ] **Step 5: `psc-demo`** — end-to-end walkthrough (`psc-doctor` → `get_facility` → `get_resources` → `search_docs` → submit a **typical small CPU RM-shared job** → poll → tail output). The demo job is a CPU job, not GPU.

- [ ] **Step 6: Verify frontmatter names match directories**

```bash
cd ~/devel/PSC-Agent
for d in plugins/psc/skills/*/; do
  n=$(grep -m1 '^name:' "$d/SKILL.md" | awk '{print $2}')
  b=$(basename "$d")
  [ "$n" = "$b" ] || echo "MISMATCH: $b has name: $n"
done
grep -rln 'hokusai\|HBW2\|mpc\b' plugins/psc/skills/ || echo "no stale hokusai refs"
```
Expected: no MISMATCH lines; no stale refs.

- [ ] **Step 7: Commit**

```bash
git add plugins/psc/skills && git commit -m "Reframe skills around Bridges-2 CPU-first default"
```

---

## Task 10: Packaging, manifests, README, AGENTS, doctor strings

**Files:**
- Modify: `.claude-plugin/marketplace.json`, `.agents/plugins/marketplace.json`, `plugins/psc/.claude-plugin/plugin.json`, `plugins/psc/.codex-plugin/plugin.json`, `plugins/psc/.mcp.json`, `README.md`, `AGENTS.md`, `server/psc_mcp/doctor.py`

**Interfaces:**
- Produces: install-ready manifests pointing at `TengxiangLii/PSC-Agent` and `./plugins/psc`; README in the standard family format.

- [ ] **Step 1: `.mcp.json`** — two servers `psc-hpc` and `psc-docs`, `--from git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server`, console scripts `psc-hpc-mcp` / `psc-docs-mcp`.

- [ ] **Step 2: Marketplace + plugin manifests** — name `psc`, marketplace name `psc-marketplace`, source `./plugins/psc`, owner `TengxiangLii` / `eipiequal21@gmail.com`, `repository` `https://github.com/TengxiangLii/PSC-Agent`, keywords `["hpc","slurm","psc","bridges-2","supercomputer"]`, Codex `displayName` "Bridges-2", defaultPrompt lines about Bridges-2, `interface.category` Productivity. Bump `version` to `0.1.0` in both plugin.json + pyproject.

- [ ] **Step 3: `doctor.py` strings** — `echo psc-ok && hostname`, check `"psc-ok"`, ingest hint `python -m psc_mcp.rag.ingest`, "the Bridges-2 default" for BM25; the embedding check already warns-only when no key — keep. Add nothing else.

- [ ] **Step 4: README.md** — standard family format:
  1. `# PSCAgent` (or `# Bridges2Agent`) one-liner ending exactly `all from the agent.`
  2. one characterization sentence: heterogeneous, CPU-first (RM/RM-shared workhorse; GPU + Extreme-Memory alternate modes).
  3. `## Install` → `### Prerequisite: uv` (copy verbatim), `### Claude Code` (`/plugin marketplace add TengxiangLii/PSC-Agent`, `/plugin install psc@psc-marketplace`, `/reload-plugins`), `### Codex` (`codex plugin marketplace add TengxiangLii/PSC-Agent`, then install `psc`, run `/psc-demo`).
  4. `## Configuration` → `~/.psc/config.json` minimal `{"ssh":{"host":"bridges2.psc.edu"},"account":"abc000000p"}`, one-line field explanations with `PSC_HOST`/`PSC_ACCOUNT`, then the BM25 note (docs search is keyword-based; no embedding key needed — semantic search can be enabled later by configuring an endpoint).

- [ ] **Step 5: AGENTS.md** — update the developer-guidance file: package `psc_mcp`, `~/.psc/`, `projects` account command, `gpu_type`, ingest `--no-embed`, and the openapi.json fetch note. Replace HBW2 specifics.

- [ ] **Step 6: Verify manifests parse and are consistent**

```bash
cd ~/devel/PSC-Agent
for f in .claude-plugin/marketplace.json .agents/plugins/marketplace.json plugins/psc/.claude-plugin/plugin.json plugins/psc/.codex-plugin/plugin.json plugins/psc/.mcp.json; do python -c "import json;json.load(open('$f'))" && echo "$f ok"; done
grep -rn 'hokusai\|RIKEN\|William Dawson\|RB999999' .claude-plugin .agents plugins/psc/*.json plugins/psc/.claude-plugin plugins/psc/.codex-plugin README.md || echo "clean"
grep -c 'all from the agent.' README.md   # expect: 1
```
Expected: all `ok`; `clean`; README count 1.

- [ ] **Step 7: Commit**

```bash
git add -A && git commit -m "Packaging: manifests, README, AGENTS, doctor for TengxiangLii/PSC-Agent"
```

---

## Task 11: Offline validation (no cluster)

**Files:**
- Modify: `server/tests/smoke.py` (module names only, for now)

- [ ] **Step 1: Byte-compile and import both servers**

```bash
cd ~/devel/PSC-Agent/server
python -c "import compileall,sys; sys.exit(0 if compileall.compile_dir('psc_mcp', quiet=1) else 1)"
python -c "import psc_mcp.hpc_server, psc_mcp.docs_server; print('imports ok')"
```
Expected: exit 0; `imports ok`.

- [ ] **Step 2: Render JobSpec for default CPU and GPU cases + run render tests**

```bash
cd ~/devel/PSC-Agent/server && python -m pytest tests/test_render.py -q
python -c "
from psc_mcp.compute import render_script
from psc_mcp.models import JobSpec, ResourceSpec, JobAttributes
print(render_script(JobSpec(executable='hostname')))
print('----')
print(render_script(JobSpec(executable='python t.py', resources=ResourceSpec(gpus=1, gpu_type='v100-32'), attributes=JobAttributes(queue_name='GPU-shared'))))
"
```
Expected: default script shows `--partition=RM-shared`, no `--gpus`; GPU script shows `--partition=GPU-shared` and `--gpus=v100-32:1`.

- [ ] **Step 3: Update `smoke.py` module + resource ids** — `psc_mcp.docs_server`, `psc_mcp.hpc_server`, `resource_id`→`"bridges2"`, tmp paths `/tmp/psc-smoke*`, default job `queue_name`→`RM-shared`, print labels `psc-hpc`/`psc-docs`. (Full live run is Task 13.)

- [ ] **Step 4: Load docs index + BM25 search offline** (already covered by Task 8 Step 3; re-run to confirm post-packaging).

```bash
cd ~/devel/PSC-Agent/server && python -c "from psc_mcp import config; import json; assert (config.DOCS_INDEX_DIR/'chunks.json').exists(); assert not (config.DOCS_INDEX_DIR/'embeddings.npy').exists(); print('bm25-only ok')"
```
Expected: `bm25-only ok`.

- [ ] **Step 5: Commit**

```bash
git add server/tests/smoke.py && git commit -m "Offline validation green; smoke.py wired to psc ids"
```

---

## Task 12: Phase 2 — live verification against Bridges-2 (user's account)

**Files:**
- Modify (if parsers need fixing): `server/psc_mcp/hpc_server.py` (`_parse_projects`), `server/psc_mcp/compute.py`

This task requires the user's Bridges-2 allocation. Configure `~/.psc/config.json`, then verify the doc-derived assumptions against reality and fix parsers. **Do not guess — run the commands.**

- [ ] **Step 1: Configure and run doctor**

```bash
cd ~/devel/PSC-Agent/server
uv tool run --quiet --from ./server psc-doctor 2>/dev/null || python -m psc_mcp.doctor
```
Expected: `✓ ssh`, `✓ slurm`, `! embedding` (BM25), `✓ docs index`. If SSH fails, help the user create `~/.psc/config.json` and `~/.ssh/config` host (via the configuring skill), or have them run probe commands with `! <cmd>`.

- [ ] **Step 2: Verify the `projects` output format and fix `_parse_projects`**

Run `run_command_on_cluster("projects")` (or `ssh bridges2.psc.edu projects`) and inspect the real columns. Adjust `_parse_projects` (Task 5) so `id` is the charge ID and, if SUs are present, capture remaining SUs into the dict. Re-run `get_projects` until it returns the user's real allocations.

- [ ] **Step 3: Confirm submit + status + GPU flag with a trivial job**

Submit `hostname` on `RM-shared`; confirm `sbatch --parsable` id parsing and `sacct` field order match `_parse_sacct` (10 `|`-fields). Then submit a 1-GPU `GPU-shared` job with `gpu_type="v100-32"` and confirm `--gpus=v100-32:1` is accepted and the GPU allocates. Fix `_SACCT_FIELDS`/parsing only if reality differs.

- [ ] **Step 4: Confirm storage env vars and paths**

`run_command_on_cluster('echo $HOME $PROJECT $LOCAL; ls -d /jet/home/$USER /ocean/projects/*/$USER 2>/dev/null')` — reconcile with `psc_config.json`; correct any path that differs.

- [ ] **Step 5: Commit any parser fixes**

```bash
git add -A && git commit -m "Phase 2: finalize projects/sacct parsers against live Bridges-2"
```

---

## Task 13: Install-path validation + smoke tests

- [ ] **Step 1: Install-path check (local package)**

```bash
cd ~/devel/PSC-Agent
uv tool run --quiet --from ./server psc-doctor
```
Expected: runs the same as Task 12 Step 1 via the packaged entry point (proves package-data is bundled). If it fails on missing data, fix `pyproject.toml` `package-data` (must include `data/*.json`, `data/*.md`, `data/docs_index/*`) — do not add client-root variables.

- [ ] **Step 2: Read-only smoke suite (no allocation needed beyond SSH)**

```bash
cd ~/devel/PSC-Agent/server && python tests/smoke.py
```
Expected: `SMOKE TEST PASSED` — docs search + facility/status/projects/fs utilities.

- [ ] **Step 3: Job smoke suite (typical CPU RM-shared job) — run last, only when all else green**

```bash
cd ~/devel/PSC-Agent/server && python tests/smoke.py --job
```
Expected: submits/polls/tails a small `RM-shared` CPU job to `completed`; container step skips gracefully if no `$HOME/*.sif`.

- [ ] **Step 4: Final full byte-compile + grep for residual source-cluster identifiers**

```bash
cd ~/devel/PSC-Agent
grep -rn 'hokusai\|HBW2\|RB999999\|riken' server/psc_mcp plugins/psc README.md --include='*.py' --include='*.md' --include='*.json' -i || echo "clean"
```
Expected: `clean`.

- [ ] **Step 5: Commit and push branch**

```bash
cd ~/devel/PSC-Agent
git add -A && git commit -m "Validate install path and smoke tests for Bridges-2 agent" --allow-empty
```
(Push only when the user asks; `main` has no commits yet, so confirm branch strategy first.)

---

## Self-Review (completed)

- **Spec coverage:** Section 1 character → Tasks 3/5/6/9/10. Section 2 layout/facts → Tasks 1/6. Section 3 config/models → Tasks 2/3. Section 4 compute/IRI → Tasks 4/5/7. Section 5 skills/docs/packaging/validation → Tasks 8/9/10/11/12/13. BM25 decision → Tasks 2/8. Repo URL → Task 10. Live access → Task 12.
- **Placeholder scan:** the only deferred detail is the exact `projects` column layout — deliberately a live-verification step (Task 12), with a tolerant parser shipped in Task 5.
- **Type consistency:** `gpu_type` (models Task 3) is consumed in compute Task 4 and hpc_server Task 5; `RESOURCE_ID="bridges2"` used consistently; console scripts `psc-hpc-mcp`/`psc-docs-mcp`/`psc-doctor` consistent across pyproject/.mcp.json/doctor.
