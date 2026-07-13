---
name: psc-demo
description: Interactive demo of the PSC Bridges-2 agent — walks through configuration health, facility info, live cluster status, docs search, filesystem access, and a typical small CPU RM-shared job submission on PSC Bridges-2.
user-invocable: true
---

# PSC Bridges-2 agent demo

Run each step in order. Present results as a readable narrative — not raw
JSON dumps. Use markdown headers and tables to make it scannable. Pause after
each step and show output before moving on.

---

## Step 1 — Configuration health check

Run `psc-doctor` (via `run_command_on_cluster` is not applicable here — this
runs locally: `uv tool run --quiet --from git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server psc-doctor`,
or `server/run.sh psc_mcp.doctor` from a checkout). Report each check
(config file, SSH, Slurm, docs index) with a pass/warn/fail line. If SSH or
config fails, stop here and point to `/psc-configuring`.

---

## Step 2 — Facility overview

Call `get_facility`. Present the key facts as a short table:
- Subsystems: RM / RM-shared / RM-512 / EM / GPU / GPU-shared — node count,
  CPU, memory per node
- Partitions: name → max nodes, cores, memory/node, max wall time (one row
  each)
- Storage tiers (`$HOME`, `$PROJECT`, `$LOCAL`, `$RAMDISK`)

Lead with one sentence: **"PSC Bridges-2 is a CPU-first supercomputer — 488
AMD EPYC 7742 Regular-Memory nodes carry the bulk of the work, with
Extreme-Memory and NVIDIA H100/L40S/V100 GPU partitions as first-class
alternate modes."**

---

## Step 3 — Live cluster status

Call `get_resources`. For each partition, show a mini utilization bar:

```
RM         ████████░░  390/488 nodes busy
RM-shared  ███░░░░░░░   nodes shared across running jobs
GPU        ██░░░░░░░░   2/10 H100 nodes busy
...
```

(Use █ for allocated, ░ for idle, scaled to ~10 chars. Add the idle count in
plain text.)

Point out which partitions have the most idle nodes right now — that's where
a job would start fastest. Note that RM-shared jobs share nodes, so its
"idle" picture is about available cores/memory on partially-used nodes, not
whole idle nodes.

---

## Step 4 — Documentation search

Call `search_docs` with *"why would my job fail to start on Bridges-2?"*

This surfaces something genuinely Bridges-2-specific: the allocation/SU
system, GPU type requirements, and quota limits that determine whether a job
can even schedule — not something you can guess from generic HPC knowledge.

Show the top result: the breadcrumb, a short excerpt, and the source. Bridges-2
ships a BM25-only docs index (no PSC-reachable shared embedding endpoint), so
say: *"Running on BM25 keyword search — Bridges-2 has no shared embedding
service configured, so this works fully offline by design, not as a
fallback."*

---

## Step 5 — Filesystem

Call `fs_ls(".")` to list the user's home directory. Show the listing
cleanly (just names, sizes, dates — no raw flag noise). Highlight anything
interesting: job scripts in `.psc/jobs/`, project directory symlinks.

Then demonstrate the filesystem tools:
1. `fs_upload("/tmp/psc-demo.txt", "hello from the PSC Bridges-2 agent\n")` —
   write a file
2. `fs_checksum("/tmp/psc-demo.txt")` — show the SHA-256
3. `fs_cp("/tmp/psc-demo.txt", "/tmp/psc-demo-copy.txt")` then `fs_checksum`
   — confirm the checksum matches

Present this as: *"Upload, checksum, copy — the filesystem toolkit."*

---

## Step 6 — Recent jobs

Call `get_job_statuses([])` (empty list = last 2 days).

If there are jobs, show them as a table: job ID | name | state | partition |
elapsed. Highlight any FAILED jobs and offer to investigate.

If there are no recent jobs, say so and move straight to Step 7.

---

## Step 7 — Test job (CPU, RM-shared)

Tell the user: *"Let's submit a quick CPU test job on RM-shared — Bridges-2's
recommended default partition — to verify end-to-end submission and
output."* (If you know the user's allocation ID, set `account`; otherwise
the configured default is used.)

Submit via `submit_job` with this spec:
```json
{
  "name": "psc-demo",
  "executable": "hostname && echo '---' && lscpu | grep -E 'Model name|Socket|Core|Thread' && echo '---' && free -h",
  "resources": {"node_count": 1, "processes_per_node": 1},
  "attributes": {"duration": 300, "queue_name": "RM-shared"}
}
```

Show the user the rendered job ID and script path. Then call
`get_job_status(<job_id>)` immediately and report the initial state + queue
message if present.

---

## Step 8 — Monitor and read output

Poll `get_job_status` once every ~15 seconds (use
`run_command_on_cluster("sleep 15")` as the wait). Stop when state is
`completed` or `failed` (or after 5 polls — tell the user to check back with
`get_job_status` if it's still queued).

Once completed, call `fs_tail(<workdir>/slurm-<job_id>.out)` (workdir is in
the status `meta_data`) and show the output. It should report the node
hostname and an AMD EPYC 7742 CPU — confirm the CPU model matches what
`get_facility` reported for RM/RM-shared.

---

## Closing

Summarize what just happened in 5 bullet points:
- Configuration and connectivity verified with `psc-doctor`
- Facility and live cluster status checked
- Documentation searched
- Filesystem explored with upload, checksum, and copy
- A CPU job submitted on RM-shared, ran, and its output (AMD EPYC node info)
  retrieved

Then say: *"From here you can submit real workloads with
/psc-submitting-jobs, monitor them with /psc-monitoring-jobs, or ask
anything about the cluster."*
