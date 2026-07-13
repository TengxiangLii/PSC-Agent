---
name: psc-submitting-jobs
description: Use when the user wants to run, submit, or launch a job (simulation, computation, benchmark, MPI/OpenMP program, GPU workload, container) on PSC Bridges-2. Covers partition selection, JobSpec construction, allocations, submission, and interactive sessions.
---

# Submitting jobs on PSC Bridges-2

Bridges-2 is CPU-first: the Regular Memory (RM) nodes carry the bulk of the
work, and **RM-shared is the recommended default** — a fractional slice of an
RM node (~2 GB of RAM per core), billed only for the cores/memory you
actually use, so it charges fewer Service Units (SUs) and tends to start
faster than a whole-node request. GPU and Extreme-Memory (EM) partitions are
first-class alternate modes for jobs that specifically need them, not the
default path.

## Workflow (default: CPU MPI/OpenMP on RM-shared)

1. **Pick the partition** — `get_facility` has the full table. Rules of thumb:
   - Most jobs (≤48h, ≤64 cores on one node) → **`RM-shared`** (default;
     fractional RM node). Use this unless the job specifically needs a whole
     node or more.
   - Needs a whole node, or a multi-node MPI job → `RM` (up to 64 nodes,
     128 cores/node, 256 GB).
   - Single-node job needing more than 256 GB but well under EM's 4 TB →
     `RM-512` (128 cores, 512 GB, up to 2 nodes).
   - Large memory that doesn't fit even in RM-512 → `EM` (24–96 cores in
     multiples of 24, up to 4 TB, batch only, up to 120h).
   - Needs a GPU → `GPU` (full node) or `GPU-shared` (fractional) — see
     Alternate mode: GPU below.
2. **Set the allocation** — Bridges-2 requires `attributes.account` (an
   allocation ID like `abc000000p`). If omitted, the configured default
   (`~/.psc/config.json`) is used. Run `projects` (via
   `run_command_on_cluster`) to check remaining SUs; jobs are rejected at
   submission when the allocation is missing, expired, or out of SUs.
3. **Stage any needed files** with `fs_upload` / `fs_mkdir` (paths are
   relative to `$HOME` unless absolute). `$HOME` has only a 25 GB quota —
   stage datasets and job working directories under `$PROJECT`
   (`/ocean/projects/<group>/<user>`) instead, and point `directory` at it.
4. **Submit with a JobSpec** via `submit_job`. Show the user the spec (or
   describe it) before submitting unless they asked to just run it. Describe
   CPU work with `processes_per_node` (MPI ranks per node) and
   `cpu_cores_per_process` (threads per rank, e.g. OpenMP) — their product
   must not exceed the partition's core limit (64 for RM-shared, 128/node for
   RM/RM-512).

   **Worked example — hybrid MPI+OpenMP on RM-shared** (8 ranks × 8 threads
   = 64 cores, the RM-shared per-node ceiling):
   ```json
   {
     "name": "cpu-hybrid",
     "executable": "module load gcc openmpi && srun --cpus-per-task=$SLURM_CPUS_PER_TASK ./a.out",
     "directory": "/ocean/projects/<group>/<user>/work",
     "resources": {"node_count": 1, "processes_per_node": 8, "cpu_cores_per_process": 8},
     "environment": {"OMP_NUM_THREADS": "8"},
     "attributes": {"duration": "2:00:00", "queue_name": "RM-shared", "account": "abc000000p"}
   }
   ```
   This renders `--ntasks-per-node=8` and `--cpus-per-task=8`; **always set
   `OMP_NUM_THREADS`** to match `cpu_cores_per_process` for threaded/OpenMP
   code, or it may run with an unintended thread count.

   Pure-MPI on a full RM node (128 ranks):
   ```json
   {
     "name": "cpu-mpi",
     "executable": "module load intel && srun ./a.out",
     "resources": {"node_count": 1, "processes_per_node": 128},
     "attributes": {"duration": "4:00:00", "queue_name": "RM", "account": "abc000000p"}
   }
   ```
   The rendered sbatch script is kept on the cluster under `~/.psc/jobs/` —
   `fs_view` it if the user wants to inspect what was submitted.
5. **Verify**: `get_job_status` right after submission. `QUEUED` with a
   `message` explains any wait; stdout lands in `<workdir>/slurm-<job_id>.out`
   (workdir comes from the status `meta_data`, and defaults to `$HOME` unless
   `directory` was set).

## Alternate mode: GPU

Set `resources.gpus` (total GPU count) **and** `resources.gpu_type` — the
type-qualified `--gpus=<type>:N` flag is what Bridges-2 requires; an
unspecified or nonexistent type is one of the most common reasons a job fails
to schedule. Valid types: `h100-80`, `l40s-48`, `v100-32`, `v100-16`. Set
`attributes.queue_name` to `GPU` (full node, up to 8 GPUs, 16 on the DGX-2) or
`GPU-shared` (fractional node) as appropriate.

```json
{
  "name": "gpu-job",
  "executable": "module load nvhpc cuda && ./gpu_app",
  "resources": {"node_count": 1, "processes_per_node": 1, "gpus": 2, "gpu_type": "v100-32"},
  "attributes": {"duration": "4:00:00", "queue_name": "GPU-shared", "account": "abc000000p"}
}
```

## Alternate mode: Extreme Memory (EM)

For working sets that don't fit even in RM-512's 512 GB. Set a large
`resources.memory` (bytes; maps to `--mem`) and `attributes.queue_name: "EM"`.
EM is **batch only** (no interactive sessions) and capped around **120
hours** — longer or interactive EM requests are rejected.

```json
{
  "name": "large-mem-job",
  "executable": "module load gcc && ./big_analysis",
  "resources": {"node_count": 1, "processes_per_node": 24, "memory": 2199023255552},
  "attributes": {"duration": "48:00:00", "queue_name": "EM", "account": "abc000000p"}
}
```

## Alternate mode: Singularity containers

Bridges-2 supports Singularity as the standard escape hatch when software
isn't available as a module, or an exact portable environment is needed. Set
`container.image` to a `.sif` path or a registry URI (e.g.
`docker://ubuntu:24.04`); GPU passthrough (`--nv`) is added automatically when
the job also requests GPUs.

```json
{
  "name": "container-job",
  "executable": "python3 train.py",
  "resources": {"node_count": 1, "processes_per_node": 1, "gpus": 1, "gpu_type": "h100-80"},
  "container": {"image": "docker://pytorch/pytorch:latest"},
  "attributes": {"duration": "2:00:00", "queue_name": "GPU-shared", "account": "abc000000p"}
}
```

## Common patterns

- **Modules**: compiler families are `aocc` (AMD, tuned for the EPYC CPUs),
  `intel` (+ MKL), `gcc`, and `nvhpc` (NVIDIA HPC SDK, for CUDA/GPU builds).
  MPI is available via Intel MPI, OpenMPI, and MVAPICH2 — pick the one that
  matches the compiler family, and never load two compiler suites or two MPI
  implementations at once (`module purge` before switching).
- **Threads**: always set `OMP_NUM_THREADS` for OpenMP/auto-parallel code.
- **Time limits**: default 1h if `duration` omitted; max 48h on RM / RM-shared
  / RM-512 / GPU / GPU-shared, 120h on EM. Format `HH:MM:SS`, seconds, or
  `D-HH:MM:SS`.
- **Step/array jobs**: dependencies via `--dependency=afterok:<id>` and
  arrays via `--array` — pass these through `attributes.custom_attributes`.
- **Interactive sessions**: Bridges-2's `interact` wrapper holds an
  allocation open (e.g. `interact -p GPU --gres=gpu:<type>:N` for GPU) —
  use `run_command_on_cluster` only for short non-interactive checks; prefer
  batch jobs submitted through `submit_job` for real work.

## Don't

- Don't run computation on the login node — submit a job.
- Don't forget the allocation — jobs without a valid, non-exhausted account
  won't run.
- Don't guess Bridges-2-specific details — use `search_docs` from the
  psc-docs server.
- Don't `cancel_job` without confirming with the user.
