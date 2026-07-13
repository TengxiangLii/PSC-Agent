# PSC Bridges-2 Guide

An original, plain-language orientation to PSC's Bridges-2 system, written for
users working through the agent. It records the site-specific facts that shape
how you ask for work — not general HPC/Linux background, and not a command
reference. Anything that changes minute to minute (queue occupancy, your SU
balance, exact module versions) is left to the live system, which the agent
queries on demand instead of trusting a frozen number here.

## Choosing a partition

Bridges-2 is CPU-first: regular-memory (RM) nodes carry the bulk of the
workload, with GPU and Extreme-Memory (EM) partitions as first-class
alternates for jobs that specifically need them.

**RM-shared is the recommended default for most jobs.** It gives you a
fractional slice of a regular-memory node (roughly 2 GB of RAM per core you
request) rather than the whole thing. Because you're billed only for the
cores and memory you actually use, RM-shared jobs charge fewer Service Units
and tend to start faster than a request for a full node — use it unless your
job specifically needs a whole node's resources.

Reach for the other partitions only when RM-shared doesn't fit:

- **RM** — a full regular-memory node (128 cores, 256 GB). Use it when a job
  genuinely needs all the cores/memory on one node, or needs multiple whole
  nodes for large MPI jobs.
- **RM-512** — the same full-node shape as RM but with 512 GB of memory
  instead of 256 GB, for memory-hungry single-node jobs that don't need EM's
  4 TB.
- **EM (Extreme Memory)** — up to 4 TB of RAM on a 96-core node (roughly 1 TB
  per 24 cores). Reserve this for jobs whose working set won't fit even in
  RM-512. EM is batch-only (no interactive sessions) and allows much longer
  wall times than the other partitions.
- **GPU / GPU-shared** — for work that needs an accelerator. GPU gives you a
  full GPU node; GPU-shared gives you a fractional slice (fewer GPUs, less
  CPU) when your job doesn't need all eight GPUs on a node.

## Requesting GPUs by type

Bridges-2 has more than one GPU generation, so a GPU request must name which
kind you want, not just how many. The available types are `h100-80`
(NVIDIA H100, 80 GB), `l40s-48` (NVIDIA L40S, 48 GB), `v100-32` (NVIDIA V100,
32 GB), and `v100-16` (NVIDIA V100, 16 GB).

When you ask the agent for GPUs, give both the count and the type — the agent
turns that into a batch request shaped like `--gpus=<type>:N` (e.g.
`--gpus=v100-32:2` for two 32 GB V100s). Omitting the type, or asking for a
type that doesn't exist on the system, is one of the most common reasons a
job fails to schedule — see Common failure modes below.

## Storage tiers and what goes where

Four storage locations, each suited to a different lifetime and access
pattern:

- **$HOME** (`/jet/home/<user>`) — your login-node home directory. Small
  quota (25 GB), meant for source code, scripts, and configuration — not
  data. Filling it up breaks logins and job submission (see Common failure
  modes).
- **$PROJECT** (`/ocean/projects/<group>/<user>`, the "Ocean" filesystem) —
  your persistent, allocation-backed storage for datasets, results, and
  anything you need to keep across jobs. This is where project data belongs.
- **$LOCAL** — node-local NVMe scratch that exists only for the lifetime of a
  job. It's the fastest storage available and a good target for staging
  inputs or writing heavy intermediate I/O during a run, but you must copy
  anything you want to keep back to $PROJECT before the job ends — it's wiped
  afterward.
- **$RAMDISK** — an in-memory scratch area on your job's nodes, faster still
  than $LOCAL but with the same rule: contents disappear when the job ends,
  so treat it as working space only.

Both $HOME and $PROJECT are purged three months after the allocation that
owns them expires, so renew or migrate data before that window closes.

## Allocations and Service Units (SUs)

Every job runs against an allocation, charged in Service Units. You (or the
agent on your behalf) name which allocation to charge with `--account`
(equivalently, the `account` field on a job request) using its ID — a short
code like `abc000000p`. If you belong to more than one allocation, ask the
agent to switch your default with `change_primary_group` rather than passing
`--account` on every job.

To see which allocations you belong to and how many SUs remain on each, ask
the agent to run the `projects` command — this is live, changing data, so it
is not restated here. A job that omits `--account` when you have no primary
group set, targets an allocation that has expired, or targets one that has
run out of SUs, will fail at submission time.

## Modules and compilers

Software on Bridges-2 is provided through environment modules, loaded by
name. The compiler families available are `aocc` (AMD's Optimizing
C/C++/Fortran Compiler, tuned for the EPYC CPUs), `intel` (Intel's compilers,
paired with MKL), `gcc` (GNU), and `nvhpc` (NVIDIA's HPC SDK, needed for
CUDA/GPU-targeted builds). MPI is available through three implementations —
Intel MPI, OpenMPI, and MVAPICH2 — selected via their own modules; pick the
one that matches the compiler family you built with. Loading conflicting
module families (e.g. two different MPI implementations, or two compiler
suites at once) at the same time is a common source of build/run failures —
`module purge` before switching. Exact installed versions change over time,
so ask the agent to list what's currently available rather than relying on a
version number here.

## Singularity containers

Bridges-2 supports Singularity for bringing your own software stack. Run a
program inside an existing image with `singularity exec`, or pull a
ready-made image straight from a public registry with
`singularity pull docker://<image>` and run that. This is the standard escape
hatch when the software you need isn't available as a module or you need an
exact, portable environment.

## Data transfer

For moving data on or off the system — especially large datasets — use the
dedicated Data Transfer Nodes at `data.bridges2.psc.edu` rather than the
regular login nodes. They support `rsync`, `scp`, `sftp`, and Globus, and are
tuned for sustained high-throughput transfer in a way the login nodes are
not.

## Common failure modes

A short list of the issues that most often stop a job before or during a
run:

- **Missing, expired, or exhausted allocation.** No `--account` given (and no
  default set), the named allocation has expired, or it's out of SUs — the
  job won't start. Check with `projects`.
- **Wrong or absent GPU type.** GPU requests must name one of `h100-80`,
  `l40s-48`, `v100-32`, `v100-16`; an unspecified or nonexistent type fails
  scheduling.
- **EM walltime/mode mismatch.** EM jobs are batch-only (no interactive
  sessions) and capped around 120 hours — an interactive EM request, or one
  asking for longer than that, will be rejected.
- **$HOME quota full.** The 25 GB home quota fills up easily if it's used for
  data instead of code; once full, logins, compiles, and job submission can
  all start failing. Move data to $PROJECT.
- **Module conflicts.** Loading two compiler suites or two MPI
  implementations together produces build or launch errors — `module purge`
  and load only the set you need.
