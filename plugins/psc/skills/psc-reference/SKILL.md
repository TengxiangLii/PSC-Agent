---
name: psc-reference
description: Use when answering any question about PSC Bridges-2 specifics — login, allocations/SUs, partitions, GPU types, modules, storage, policies — or when unsure about a cluster detail. Search the built-in guide or check live state instead of guessing.
---

# Bridges-2 documentation reference

Do not answer Bridges-2-specific questions from memory — ground answers in
the built-in guide, and prefer live state for anything that changes over
time.

## Workflow

1. `search_docs` (psc-docs server) with the user's question. Cite the
   returned source in your answer.
2. If results look incomplete, `list_doc_sections` shows the full table of
   contents; `read_doc_section` reads a section in full by its breadcrumb.
3. For anything current or precise — node counts, installed module versions,
   queue occupancy, your SU balance, disk usage — **check live state**, since
   the guide deliberately doesn't freeze these:
   - `get_facility` / `get_resources` / `get_resource` (psc-hpc) for
     partitions and node state.
   - `run_command_on_cluster` for `module avail` (software), `projects`
     (allocations and remaining SUs), `du -sh $HOME` / `du -sh $PROJECT`
     (disk usage).
4. If still uncovered, point the user to the Bridges-2 User Guide
   (https://www.psc.edu/resources/bridges-2/user-guide/) or PSC support
   (help@psc.edu) for account, allocation, or policy questions.

## Orientation (stable facts)

Bridges-2 is a heterogeneous, **CPU-first** Slurm cluster: Regular Memory
(RM) nodes carry the bulk of the work, with GPU and Extreme-Memory (EM)
partitions as first-class alternates. Login node: `bridges2.psc.edu`; data
transfer node (for large transfers, via `rsync`/`scp`/`sftp`/Globus):
`data.bridges2.psc.edu`.

### Partitions

| Partition   | Default | Max nodes | Cores                       | Memory              | Max walltime | Notes |
|-------------|---------|-----------|------------------------------|----------------------|--------------|-------|
| `RM`        | no      | 64        | 128/node                     | 256 GB/node          | 48:00:00     | Full regular-memory nodes |
| `RM-shared` | **yes** | 1         | up to 64 (fractional)        | ~2 GB/core           | 48:00:00     | Fractional RM node — recommended default; fewer SUs, faster start |
| `RM-512`    | no      | 2         | 128/node                     | 512 GB/node          | 48:00:00     | Same shape as RM, more memory |
| `EM`        | no      | 1         | 24–96 (multiples of 24)      | up to 4 TB/node      | 120:00:00    | Extreme Memory; batch only, no interactive |
| `GPU`       | no      | —         | —                             | —                    | 48:00:00     | Full GPU node; `--gpus=<type>:N` |
| `GPU-shared`| no      | —         | —                             | —                    | 48:00:00     | Fractional GPU node |

`get_facility` returns this table live (plus node counts per subsystem);
`get_resources` / `get_resource` return current allocated/idle/other node
counts per partition.

### GPU types

Request GPUs by count **and** type — `h100-80` (NVIDIA H100, 80 GB),
`l40s-48` (NVIDIA L40S, 48 GB), `v100-32` (NVIDIA V100, 32 GB), `v100-16`
(NVIDIA V100, 16 GB). Available on both `GPU` and `GPU-shared`. 1–8 GPUs per
job (16 on the single DGX-2 node).

### Storage tiers

| Tier        | Path                              | Lifetime / quota |
|-------------|------------------------------------|-------------------|
| `$HOME`     | `/jet/home/<user>`                 | 25 GB quota — source code, scripts, config; not data |
| `$PROJECT`  | `/ocean/projects/<group>/<user>`   | Allocation-dependent quota; persistent project storage (datasets, results) |
| `$LOCAL`    | node-local NVMe scratch             | Deleted at job end; fastest per-job I/O |
| `$RAMDISK`  | in-memory workspace on job's nodes  | Lost at job end |

`$HOME` and `$PROJECT` are purged 3 months after the owning allocation
expires. Use the `data.bridges2.psc.edu` DTNs for large transfers, not the
login node.

### Allocations

Every job charges an allocation (Service Units, SUs) named by
`attributes.account` (an ID like `abc000000p`), falling back to the
configured default. Commands (via `run_command_on_cluster`):
- `projects` — list allocations you belong to and remaining SUs.
- `change_primary_group` — change which allocation is the Slurm default.

### Key modules

Compiler families: `aocc` (AMD, tuned for the EPYC 7742 CPUs), `intel`
(+ MKL), `gcc`, `nvhpc` (NVIDIA HPC SDK, for CUDA/GPU builds). MPI: Intel
MPI, OpenMPI (`openmpi`), MVAPICH2 (`mvapich2`) — pick the one matching your
compiler family; `module purge` before switching families. Use
`module avail` (via `run_command_on_cluster`) for exact installed versions,
since these change over time.

## Keeping the guide fresh

The docs index is built from `server/psc_mcp/data/psc_guide.md` (an
original guide, not the vendor manual). To revise it, edit that file and
rebuild: `python -m psc_mcp.rag.ingest`. Bridges-2 has no PSC-reachable
shared embedding endpoint, so search runs on BM25 keyword matching by
default (unlike some sibling HPC-agent plugins that use a shared semantic
embedding service) — this is expected, not a degraded state.
