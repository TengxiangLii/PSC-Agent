---
name: psc-monitoring-jobs
description: Use when the user asks about the status, progress, output, history, or failure of jobs on PSC Bridges-2, or about queue and node availability.
---

# Monitoring jobs on PSC Bridges-2

## Status checks

- **One job**: `get_job_status` — `state` is normalized (QUEUED/ACTIVE/
  COMPLETED/FAILED/CANCELED); `meta_data.native_state` is Slurm's raw state.
  A QUEUED or HELD job's `message` field carries the `squeue` wait reason
  (`Resources`, `Priority`, `AssocGrpCPUMinsLimit`, …).
- **Several/recent jobs**: `get_job_statuses` with an empty list (last 2
  days), or pass specific job IDs to check several at once.
- **Cluster availability**: `get_resources` — per-partition allocated/idle/
  other/total node counts. Idle nodes on RM-shared/RM mean a CPU job should
  start quickly; check GPU/GPU-shared idle counts before assuming a GPU job
  will queue for a while.
- **Allocation / SU budget**: `run_command_on_cluster("projects")` — jobs are
  rejected at submission once an allocation's SUs are used up, or if the
  allocation has expired.

## Job output and failure triage

1. Stdout/stderr default to `<workdir>/slurm-<job_id>.out`, where `workdir`
   comes from the status record's `meta_data` (it's `$HOME` unless the
   JobSpec's `directory` was set, e.g. to somewhere under `$PROJECT`). Read
   it with `fs_tail` (or `fs_head` / `fs_view` for the whole file).
2. Common Bridges-2 failure modes:
   - **Missing, expired, or exhausted allocation** → job is rejected at
     submission, or a queued job never starts. Check with
     `run_command_on_cluster("projects")` and confirm `--account` (or the
     configured default) names a valid, non-expired allocation with SUs
     remaining.
   - **Wrong or absent GPU type** → GPU/GPU-shared jobs must specify one of
     `h100-80`, `l40s-48`, `v100-32`, `v100-16` in `gpu_type`; an unspecified
     or nonexistent type fails scheduling. Check the JobSpec that was
     submitted (see step 3 below).
   - **EM walltime/mode mismatch** → EM jobs are batch-only (no interactive
     sessions) and capped around 120 hours; an interactive EM request, or one
     asking for a longer walltime, is rejected.
   - **`$HOME` quota full** → the 25 GB home quota fills up fast if used for
     data instead of code; once full, logins, compiles, staging files with
     `fs_upload`, and job submission can all start failing. Check with
     `run_command_on_cluster("du -sh $HOME")` and move data to `$PROJECT`
     (Ocean).
   - **Module conflicts** → loading two compiler suites (e.g. `aocc` and
     `intel`) or two MPI implementations together produces build/launch
     errors; `module purge` before loading the intended set.
3. The exact script that was submitted is kept under `~/.psc/jobs/` on the
   cluster — `fs_view` it when debugging a failure (partition, `--account`,
   `--gpus`, `--mem`, and module/environment lines are all visible there).

## Live job inspection

For an ACTIVE job, peek at its node with:
`run_command_on_cluster("squeue --jobs=<id> --long")` for the node list, then
`run_command_on_cluster("srun --overlap --jobid <id> <command>")` for a quick
check on the allocated node (e.g. `top -bn1`, or `nvidia-smi` for a GPU job).

## Changing a queued or running job

`update_job` (backed by `scontrol update`) can rename a job or change its
partition/account/reservation while it is still queued. It can also change the
wall-clock limit, but Bridges-2 only lets a normal user **lower** a job's
`TimeLimit`, never raise it — asking for more time returns
`Access/permission denied`. If a job needs more wall time than it was given,
cancel it and resubmit with a larger `duration`.
