"""MCP server for PSC Bridges-2, modeled on the IRI Facility API.

Tool groups mirror the IRI resource groups (facility, status, compute,
filesystem); each operation is executed on the Bridges-2 login node over SSH
via remotemanager, since Bridges-2 does not expose a REST facility API itself.
Coverage of the full API is tracked in IRI_CHECKLIST.md at the repo root.
"""
import re
import shlex

from mcp.server.fastmcp import FastMCP

from psc_mcp import compute, config
from psc_mcp.middleware import quote_path, run_command, write_remote_file
from psc_mcp.models import CompressionType, Job, JobSpec
from psc_mcp.serving import serve

mcp = FastMCP("psc-hpc")

RESOURCE_ID = "bridges2"


def _check_resource(resource_id: str) -> None:
    if resource_id != RESOURCE_ID:
        raise ValueError(f"Unknown resource '{resource_id}'; this server manages '{RESOURCE_ID}'")


# === facility ================================================================

@mcp.tool()
def get_facility() -> dict:
    """Describe the Bridges-2 facility: subsystems, partitions, modules, storage, conventions.

    Static reference data (no SSH round-trip). Bridges-2 is a heterogeneous,
    CPU-first system; the RM / RM-shared partitions (128-core AMD EPYC,
    256 GB) carry most work, with GPU (H100/L40S/V100) and Extreme-Memory
    (4 TB) partitions as alternate modes. (IRI: GET /facility)
    """
    return config.load_cluster_config()


# === status ==================================================================

@mcp.tool()
def get_resources() -> list[dict]:
    """List compute resources and their live state. (IRI: GET /status/resources)

    Returns the Bridges-2 resource with a per-partition node-state summary
    (allocated/idle/other/total) from sinfo.
    """
    return [_resource_detail()]


@mcp.tool()
def get_resource(resource_id: str = RESOURCE_ID) -> dict:
    """Get detailed state for a single resource. (IRI: GET /status/resources/{resource_id})

    Includes per-partition node counts and any drained/draining nodes with
    their reasons (from sinfo -R).
    """
    _check_resource(resource_id)
    return _resource_detail(include_drain=True)


def _resource_detail(include_drain: bool = False) -> dict:
    summary = run_command("sinfo --summarize --format='%P|%a|%l|%F'")
    partitions = []
    for line in summary.strip().splitlines():
        parts = line.split("|")
        if len(parts) != 4 or parts[0] == "PARTITION":
            continue
        alloc, idle, other, total = parts[3].split("/")
        partitions.append({
            "partition": parts[0].rstrip("*"),
            "available": parts[1],
            "time_limit": parts[2],
            "nodes": {"allocated": int(alloc), "idle": int(idle),
                      "other": int(other), "total": int(total)},
        })
    resource: dict = {
        "id": RESOURCE_ID,
        "type": "compute",
        "description": "PSC Bridges-2 (AMD EPYC 7742 CPU nodes; heterogeneous with H100/L40S/V100 GPU and 4 TB Extreme-Memory partitions)",
        "partitions": partitions,
    }
    if include_drain:
        drain = run_command("sinfo -R --format='%N|%T|%E' --noheader")
        drained = []
        for line in drain.strip().splitlines():
            parts = line.split("|", 2)
            if len(parts) == 3:
                drained.append({"nodes": parts[0], "state": parts[1], "reason": parts[2]})
        resource["drained_nodes"] = drained
    return resource


# === account =================================================================

# Grant charge IDs look like 3+ letters + digits + trailing 'p' (e.g. tra210016p).
_PROJECT_ID = re.compile(r"([a-z]{2,}\d{4,}p)\b")


def _parse_projects(output: str) -> list[dict]:
    """Parse `projects` output into IRI project dicts.

    Bridges-2's `projects` command renders each allocation as a Unicode box
    whose header line carries the grant charge ID (e.g. tra210016p), the
    allocation title, and a ⭐ / [Default] marker for the default allocation.
    Per-resource SU balances live on later lines of the box (surfaced by the
    allocation endpoints, not here). We key on the charge-ID token — the value
    used as JobAttributes.account / sbatch --account — deduping since the same
    ID can reappear in an /ocean/projects path row.
    """
    projects: list[dict] = []
    seen: set[str] = set()
    for line in output.splitlines():
        m = _PROJECT_ID.search(line)
        if not m or m.group(1) in seen:
            continue
        pid = m.group(1)
        seen.add(pid)
        # Title: text after "<id>:" up to " (PI:", " [", or a box-drawing char.
        after = line.split(pid, 1)[1].lstrip(": ")
        title = re.split(r"\s*\(PI:|\s*\[|[│╮╭╯╰─━]", after)[0].strip()
        projects.append({
            "id": pid,
            "title": title or None,
            "default": "⭐" in line or "[Def" in line,
        })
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


# === compute =================================================================

@mcp.tool()
def submit_job(spec: JobSpec, resource_id: str = RESOURCE_ID) -> dict:
    """Submit a job described by a JobSpec. (IRI: POST /compute/job/{resource_id})

    The spec is rendered as an sbatch script (kept under ~/.psc/jobs/ on
    the cluster for auditability) and submitted. Returns the job_id and the
    script path. Bridges-2 notes: attributes.queue_name picks the partition
    (RM-shared default, RM/RM-512 for full CPU nodes, EM for large memory,
    GPU/GPU-shared for GPUs); attributes.account (an allocation ID like
    abc000000p) is required and falls back to the configured default;
    request GPUs with resources.gpus + resources.gpu_type.
    """
    _check_resource(resource_id)
    return compute.submit(spec)


@mcp.tool()
def get_job_status(job_id: str, resource_id: str = RESOURCE_ID) -> Job:
    """Get the normalized status of one job. (IRI: GET /compute/status/...)

    state is the normalized IRI state (QUEUED/ACTIVE/COMPLETED/FAILED/
    CANCELED); native_state is Slurm's. For queued jobs, reason explains
    the wait. Job stdout defaults to <workdir>/slurm-<job_id>.out — read it
    with fs_tail or fs_view.
    """
    _check_resource(resource_id)
    jobs = compute.get_statuses([job_id])
    if not jobs:
        raise ValueError(f"Job {job_id} not found")
    return jobs[0]


@mcp.tool()
def get_job_statuses(job_ids: list[str], resource_id: str = RESOURCE_ID) -> list[Job]:
    """Get statuses for several jobs at once, or recent jobs when job_ids is
    empty. (IRI: POST /compute/status/{resource_id})
    """
    _check_resource(resource_id)
    if job_ids:
        return compute.get_statuses(job_ids)
    # No IDs given: current user's jobs from the last two days.
    return compute.get_recent_statuses()


@mcp.tool()
def update_job(
    job_id: str,
    time_limit: str | None = None,
    name: str | None = None,
    partition: str | None = None,
    account: str | None = None,
    reservation: str | None = None,
    resource_id: str = RESOURCE_ID,
) -> Job:
    """Update a queued or running job. (IRI: PUT /compute/job/{resource_id}/{job_id})

    All fields are optional — only supplied ones are changed.
    time_limit: new wall time as HH:MM:SS or D-HH:MM:SS (works on running jobs too).
      On Bridges-2 a non-privileged user may only *lower* TimeLimit, not raise it
      (raising returns "Access/permission denied") — to extend a job, cancel and
      resubmit with a larger duration.
    partition, account, reservation: only valid while the job is still queued.
    """
    _check_resource(resource_id)
    mapping = {
        "TimeLimit": time_limit,
        "Name": name,
        "Partition": partition,
        "Account": account,
        "Reservation": reservation,
    }
    updates = " ".join(f"{k}={shlex.quote(v)}" for k, v in mapping.items() if v is not None)
    if not updates:
        raise ValueError("No fields to update — supply at least one argument")
    run_command(f"scontrol update job {shlex.quote(job_id)} {updates}")
    jobs = compute.get_statuses([job_id])
    if not jobs:
        raise ValueError(f"Job {job_id} not found after update")
    return jobs[0]


@mcp.tool()
def cancel_job(job_id: str, resource_id: str = RESOURCE_ID) -> Job | str:
    """Cancel a queued or running job and report its resulting state.
    (IRI: DELETE /compute/cancel/{resource_id}/{job_id})
    """
    _check_resource(resource_id)
    return compute.cancel(job_id)


# === filesystem ==============================================================
# Paths are relative to the home directory unless absolute.

@mcp.tool()
def fs_ls(path: str = ".", show_hidden: bool = False) -> str:
    """List a directory on the cluster. (IRI: GET /filesystem/ls)"""
    flags = "-la" if show_hidden else "-l"
    return run_command(f"ls {flags} {quote_path(path)}")


@mcp.tool()
def fs_stat(path: str) -> str:
    """Stat a file or directory on the cluster. (IRI: GET /filesystem/stat)"""
    return run_command(f"stat {quote_path(path)}")


@mcp.tool()
def fs_view(path: str) -> str:
    """Read a whole text file on the cluster (output capped at 200KB).
    (IRI: GET /filesystem/view) For large files use fs_head/fs_tail.
    """
    return run_command(f"cat {quote_path(path)}")


@mcp.tool()
def fs_head(path: str, lines: int = 50) -> str:
    """Read the first lines of a file on the cluster. (IRI: GET /filesystem/head)"""
    return run_command(f"head -n {int(lines)} {quote_path(path)}")


@mcp.tool()
def fs_tail(path: str, lines: int = 50) -> str:
    """Read the last lines of a file on the cluster — e.g. a job's
    slurm-<job_id>.out. (IRI: GET /filesystem/tail)
    """
    return run_command(f"tail -n {int(lines)} {quote_path(path)}")


@mcp.tool()
def fs_mkdir(path: str) -> str:
    """Create a directory (and parents) on the cluster. (IRI: POST /filesystem/mkdir)"""
    quoted = quote_path(path)
    return run_command(f"mkdir -p {quoted} && echo created: $(realpath {quoted})")


@mcp.tool()
def fs_upload(path: str, content: str, binary: bool = False) -> str:
    """Write a file on the cluster, creating parent directories.
    (IRI: POST /filesystem/upload — max 5 MB)

    For text files pass the content directly (binary=False, the default).
    For binary files pass the content as base64 and set binary=True; it will
    be decoded before writing. Use fs_compress + fs_download for files over 5 MB.
    """
    import base64 as _b64
    raw: str | bytes
    if binary:
        raw = _b64.b64decode(content)
    else:
        raw = content
    size = len(raw) if isinstance(raw, bytes) else len(raw.encode())
    if size > 5 * 1024 * 1024:
        raise ValueError(f"Content is {size:,} bytes — exceeds 5 MB upload limit.")
    abs_path = write_remote_file(path, raw)
    return f"Wrote {size:,} bytes to {abs_path}"


@mcp.tool()
def fs_checksum(path: str) -> str:
    """SHA-256 checksum of a file on the cluster. (IRI: GET /filesystem/checksum)"""
    return run_command(f"sha256sum {quote_path(path)}")


@mcp.tool()
def fs_download(path: str) -> str:
    """Download a small file from the cluster as base64. (IRI: GET /filesystem/download)

    Capped at 5 MB (matching IRI spec). Use fs_compress first for larger files,
    then download the archive. The caller can base64-decode and write locally.
    """
    size_out = run_command(f"stat -c %s {quote_path(path)}")
    size = int(size_out.strip())
    if size > 5 * 1024 * 1024:
        raise ValueError(
            f"File is {size:,} bytes — exceeds 5 MB limit. "
            f"Compress it first with fs_compress, or transfer with: "
            f"scp bridges2:{path} ."
        )
    return run_command(f"base64 {quote_path(path)}")


@mcp.tool()
def fs_cp(src: str, dst: str) -> str:
    """Copy a file or directory on the cluster. (IRI: POST /filesystem/cp)

    Uses cp -r so it works for both files and directories.
    """
    return run_command(f"cp -r {quote_path(src)} {quote_path(dst)} && echo ok")


@mcp.tool()
def fs_mv(src: str, dst: str) -> str:
    """Move or rename a file or directory on the cluster. (IRI: POST /filesystem/mv)

    Destructive — the source path will no longer exist after this call.
    """
    return run_command(f"mv {quote_path(src)} {quote_path(dst)} && echo ok")


@mcp.tool()
def fs_chmod(path: str, mode: str) -> str:
    """Change file permissions on the cluster. (IRI: PUT /filesystem/chmod)

    mode is an octal string, e.g. '755' or '644'.
    """
    return run_command(f"chmod {shlex.quote(mode)} {quote_path(path)} && echo ok")


@mcp.tool()
def fs_chown(path: str, owner: str = "", group: str = "") -> str:
    """Change file ownership on the cluster. (IRI: PUT /filesystem/chown)

    Supply owner, group, or both. Normal users can only change group to one
    they belong to; changing owner requires root.
    """
    if not owner and not group:
        raise ValueError("Provide at least one of owner or group")
    spec = owner + (":" + group if group else "")
    return run_command(f"chown {shlex.quote(spec)} {quote_path(path)} && echo ok")


@mcp.tool()
def fs_symlink(path: str, link_path: str) -> str:
    """Create a symbolic link on the cluster. (IRI: POST /filesystem/symlink)

    path is the target; link_path is the new symlink to create.
    """
    return run_command(
        f"ln -s {quote_path(path)} {quote_path(link_path)} && echo ok"
    )


_COMPRESSION_FLAGS = {
    CompressionType.NONE: "",
    CompressionType.GZIP: "z",
    CompressionType.BZIP2: "j",
    CompressionType.XZ: "J",
}


@mcp.tool()
def fs_compress(
    target_path: str,
    path: str | None = None,
    match_pattern: str | None = None,
    dereference: bool = False,
    compression: CompressionType = CompressionType.GZIP,
) -> str:
    """Create an archive on the cluster. (IRI: POST /filesystem/compress)

    target_path: path of the archive to create.
    path: source file or directory (defaults to current directory).
    match_pattern: regex passed to find -regex to filter files.
    dereference: follow symlinks (-h).
    compression: gzip (default), bzip2, xz, or none.
    """
    flag = _COMPRESSION_FLAGS[compression]
    deref = "h" if dereference else ""
    tar_flags = f"-{deref}c{flag}f"

    if match_pattern:
        src = quote_path(path or ".")
        pattern = shlex.quote(match_pattern)
        cmd = (
            f"find {src} -regex {pattern} -print0 | "
            f"tar {tar_flags} {quote_path(target_path)} --null -T -"
        )
    else:
        src = quote_path(path or ".")
        cmd = f"tar {tar_flags} {quote_path(target_path)} {src}"

    return run_command(cmd + " && echo ok")


@mcp.tool()
def fs_extract(
    path: str,
    target_path: str,
    compression: CompressionType = CompressionType.GZIP,
) -> str:
    """Extract an archive on the cluster. (IRI: POST /filesystem/extract)

    path: archive file to extract.
    target_path: directory to extract into (created if absent).
    compression: gzip (default), bzip2, xz, or none.
    """
    flag = _COMPRESSION_FLAGS[compression]
    tar_flags = f"-x{flag}f"
    return run_command(
        f"mkdir -p {quote_path(target_path)} && "
        f"tar {tar_flags} {quote_path(path)} -C {quote_path(target_path)} && echo ok"
    )


# === extensions (not part of the IRI API) ====================================

@mcp.tool()
def run_command_on_cluster(command: str) -> str:
    """Run an arbitrary shell command on the Bridges-2 login node (extension —
    not an IRI endpoint).

    Use only when no dedicated tool fits, e.g. 'module avail' to list software,
    'projects' to check allocation/SU balance, or 'du -sh $PROJECT' for disk
    usage. Runs under a login shell from the home directory; returns
    stdout+stderr. Do not run heavy computation on the login node — submit a
    job instead.
    """
    return run_command(command)


def main():
    serve(mcp)


if __name__ == "__main__":
    main()
