# PSC Bridges-2 Agent — Design

**Date:** 2026-07-13
**Status:** Approved (design), pending implementation plan
**Source repo:** ported from `~/devel/Tsubame4-agent` (`tsubame_mcp`), following its `PORTING.md`
**Target repo:** `git@github.com:TengxiangLii/PSC-Agent.git` (branch `main`)
**Reference docs:** https://www.psc.edu/resources/bridges-2/user-guide/

## Goal

A working MCP plugin for PSC Bridges-2 that follows the same architecture as the
Tsubame4-agent / hokusai-hpc family, passes `doctor.py`, and exposes the same
IRI-grouped tool surface (adapted to Bridges-2's Slurm dialect and filesystem).
Deliverable is a **faithful port** that adapts Bridges-2's *character*, not just
its strings.

## Key decisions

- **Cluster access:** the user has a Bridges-2 allocation → Phase 2 live
  verification is in scope (probe commands run via the built server's SSH layer
  or by the user directly).
- **Docs RAG:** **BM25-only** over an original, plain-language Bridges-2 guide.
  There is no PSC-reachable shared embedding endpoint (RIKEN's BGE-M3 is
  RIKEN-internal; Tsubame already ships BM25-only for the same reason).
  `EMBED_BASE_URL`/`EMBED_MODEL` stay empty constants; a vector index can be
  added later by pointing them at an endpoint and re-running ingest.
- **Packaging URL:** `git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server`.

## Section 1 — Machine character (the crux of the port)

Bridges-2 is **heterogeneous with a CPU-first default** — distinct from all three
existing reference ports (GPU-first AI4S, CPU-first HOKUSAI, heterogeneous-testbed
RCCS Cloud). It combines a clear CPU workhorse with first-class GPU and
extreme-memory tiers:

- **RM / RM-shared is the workhorse.** 128-core AMD EPYC 7003, 256 GB nodes. PSC
  explicitly recommends `RM-shared` (fractional-node, ~2 GB/core) as the default
  because it charges fewer SUs and starts sooner.
- **GPU is a strong secondary** (not the default): H100-80, L40S-48, V100-32,
  V100-16 partitions plus a 16-GPU DGX-2 node. Requested as `--gpus=<type>:N`
  (batch) / `--gres=gpu:<type>:N` (interactive).
- **EM (Extreme Memory)** 4 TB / 96-core nodes are a third mode for large-memory
  serial/threaded work (~1 TB per 24 cores; batch only, 120 h walltime).

**Emphasis propagated everywhere:** default partition `RM-shared`, default job is
a small CPU job with `gpus=None`, and the skills/`/demo`/`get_facility` blurb lead
with CPU/MPI+OpenMP — with GPU and EM presented as documented alternate modes
(RCCS-style partition guidance kept prominent because the machine is genuinely
multi-modal).

## Section 2 — Package layout & static facts

- New package `psc_mcp` under `server/` (mirrors `tsubame_mcp`). Console scripts:
  `psc-hpc-mcp`, `psc-docs-mcp`, `psc-doctor`.
- `server/psc_mcp/data/psc_config.json` — authored from the guide:
  - **Partitions** with cores / mem / walltime:
    - `RM` — full node, 128 cores, 256 GB, 72 h
    - `RM-shared` — ≤64 cores, 2 GB/core, 256 GB node, 72 h — **default**
    - `RM-512` — 128 cores, 512 GB, 72 h (full nodes only)
    - `EM` — 24–96 cores (multiples of 24), 4 TB, 120 h, batch only
    - `GPU` — full GPU node, 72 h
    - `GPU-shared` — fractional GPU, 72 h
  - **GPU inventory:** H100-80 (10 nodes, 8×80 GB, 2 TB RAM), L40S-48 (3 nodes,
    8×48 GB, 1 TB), V100-32 (24 nodes, 8×32 GB, 512 GB), V100-32 DGX-2 (1 node,
    16×32 GB, 1.5 TB), V100-16 (9 nodes, 8×16 GB, 192 GB). GPU types:
    `h100-80`, `l40s-48`, `v100-32`, `v100-16`.
  - **Storage:** `$HOME` `/jet/home/USER` (25 GB), `$PROJECT` (Ocean)
    `/ocean/projects/GROUP/USER`, `$LOCAL` (node-local, purged at job end),
    `$RAMDISK`. Purge: home/project 3 months after allocation expires.
  - **SSH:** login `bridges2.psc.edu`, DTN `data.bridges2.psc.edu`.
  - **Containers:** Singularity. **Modules:** environment modules
    (aocc/intel/gcc/nvhpc compilers; Intel MPI / OpenMPI / MVAPICH2).
- `get_facility` returns usage-aware data leading with the RM/CPU subsystem.

## Section 3 — config.py & models.py (defaults encode the character)

**config.py**
- `ssh_host()` default `bridges2.psc.edu`.
- `default_account()` — Bridges-2 requires `-A <allocation>` (format like
  `abc000000p`). Resolved: env `PSC_ACCOUNT` > `~/.psc/config.json` > none.
- `EMBED_BASE_URL` / `EMBED_MODEL` empty constants (BM25). `embed_api_key()`
  kept for future use (env `PSC_EMBED_API_KEY`).
- Env-var precedence chain renamed to `PSC_HOST`, `PSC_ACCOUNT`,
  `PSC_EMBED_API_KEY`, `PSC_CONFIG`. Config file `~/.psc/config.json`.
- `DOCS_SOURCE` → `data/psc_guide.md`; `DOCS_SITE_BASE` → the user-guide URL.

**models.py**
- Keep PSI/J shapes (`JobSpec`, `ResourceSpec`, `JobAttributes`, `JobState`).
- Defaults set from the usage model: `JobAttributes.queue_name="RM-shared"`,
  `ResourceSpec` default `node_count=1` with a small core request (default 4
  cores, matching RM-shared's fractional-node norm) and `gpus=None`. Exact field
  names follow the existing `ResourceSpec` shape; only the default *values*
  change.
- GPU field named **`gpus`** mapping to Bridges-2's batch flag `--gpus=<type>:N`;
  a companion `gpu_type` (e.g. `v100-32`) qualifies the type. Document this
  site-specific naming in `IRI_CHECKLIST.md`.
- `map_slurm_state()` kept (Bridges-2 is Slurm); normalized states unchanged.

## Section 4 — compute.py & IRI coverage

**compute.py** (Slurm dialect, same interface):
- `render_script(spec)` — default `--partition RM-shared`; inject
  `-A <default_account()>` when `attributes.account` unset; emit
  `--gpus=<type>:N` only when GPUs requested; Singularity for container jobs;
  write scripts to `~/.psc/jobs/<name>-<timestamp>.sh`.
- `submit`, `get_statuses`, `get_recent_statuses`, `cancel` — Slurm
  `sbatch`/`sacct`/`scancel`, verified live in Phase 2.

**IRI coverage re-decided for Bridges-2** (never inherited):
- Walk `IRI_CHECKLIST.md` row by row.
- `get_projects` / `project_allocations` / `user_allocations` — Bridges-2 exposes
  allocation & SU accounting via the `projects` command → **implement** (mark the
  source-vs-target difference in the note).
- Drop any source tool with no Bridges-2 counterpart; mark non-IRI extensions
  (e.g. `run_command_on_cluster`) as such.

## Section 5 — skills, docs, packaging, validation

**Skills** (`plugins/psc/skills/`), reframed around the CPU-first default:
- `psc-configuring` — SSH to `bridges2.psc.edu`, allocation ID, `~/.psc/config.json`.
- `psc-submitting-jobs` — leads with MPI/OpenMP rank/thread layout on `RM-shared`
  + `module load`; GPU (`--gpus`) and EM (4 TB) as alternate modes; container jobs.
- `psc-monitoring-jobs` — polling, reading output, diagnosing failures (missing
  `-A`/out of SUs, wrong GPU type, EM walltime, module conflicts).
- `psc-reference` — Bridges-2 quick reference (partitions, storage, GPU types).
- `psc-demo` — end-to-end walkthrough; typical test job = small CPU RM-shared job.

**Docs RAG:** author original `psc_guide.md` (facts only, no copied vendor text;
omit generic HPC/Linux background and anything queryable live). `ingest.py` chunks
markdown by heading → `chunks.json` committed; no `embeddings.npy` (BM25).

**Packaging:** root `.claude-plugin/marketplace.json` + `.agents/plugins/marketplace.json`
(both point at `./plugins/psc`); `plugins/psc/.claude-plugin/plugin.json`,
`plugins/psc/.codex-plugin/plugin.json`, `plugins/psc/.mcp.json` (uv-based,
client-neutral, `TengxiangLii/PSC-Agent@main`). README in the standard family
format.

**Validation:**
1. `doctor.py` — config, SSH, Slurm CLI, embedding (warn-only, BM25), docs chunks.
2. Offline — byte-compile, import both servers, render JobSpec for default CPU
   **and** GPU cases (confirm flags + account fallback), load docs index, run
   `search_docs` (method=bm25).
3. Install-path — `uv tool run --from ./server psc-doctor`, then the GitHub `main`
   URL after package-data lands.
4. **Phase 2 live** (user's account) — probe `sbatch`/`sacct` output formats, the
   `--gpus` flag, `projects` output, and storage paths; finalize parsers.
5. Smoke tests — read-only suite offline; `--job` submits a typical CPU job last.

## Out of scope

- Vector/semantic docs search (BM25 only for now).
- Any tool with no Bridges-2 capability behind it.
- Non-Slurm scheduler support.
