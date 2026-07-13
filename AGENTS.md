# PSCAgent — agent instructions

Claude Code and Codex plugin for the **PSC Bridges-2** supercomputer: two MCP
servers (`psc-hpc` for Slurm, `psc-docs` for documentation RAG) plus skills.
See README.md for the user-facing overview.

Bridges-2 is a **heterogeneous, CPU-first** machine: the RM and RM-shared
partitions (128-core AMD EPYC 7742 nodes) carry the bulk of the work. GPU /
GPU-shared (H100-80, L40S-48, V100-32, V100-16) and Extreme Memory (4 TB EM)
are alternate modes for specialized work — treat them as optional, secondary
resources, not the default.

## Design rules (read before changing code)

- **The `psc-hpc` tool surface mirrors the IRI Facility API** (DOE standard).
  The reference spec is **not committed** (it is ALCF's, with no redistribution
  license); fetch a working copy when you need it for coverage work —
  `curl -s https://api.alcf.anl.gov/openapi.json -o openapi.json` (git-ignored).
  Before adding, renaming, or removing a tool, check `IRI_CHECKLIST.md` — new
  tools should map to an IRI endpoint and the checklist must be updated.
  Extensions with no IRI counterpart (like `run_command_on_cluster`) are allowed
  but must be marked as such. When porting, **re-decide coverage per machine** —
  the checklist verdicts are machine-specific (an endpoint can be implementable on
  one machine and not another); see PORTING.md.
- **All cluster interaction goes through `server/psc_mcp/middleware.py`**
  (`run_command` / `write_remote_file`). Never shell out to ssh directly from
  tool code. Middleware enforces three conventions in one place: commands run
  under a **login shell** (Slurm on Bridges-2 resolves through the login
  profile), the working directory is **$HOME** (relative paths resolve there),
  and payloads travel **base64-encoded** (quote-proof). Output is capped at 200KB.
- **Never write to stdout in server code** — the MCP stdio transport uses it
  for JSON-RPC and any stray print corrupts the session. Log to stderr.
  remotemanager prints progress to stdout; middleware redirects it.
- **Tools are thin verbs; workflow knowledge lives in `plugins/psc/skills/`.** If you're
  writing a long docstring telling the model *when* to do something, it
  probably belongs in a SKILL.md instead.
- **The MCP runtime must be self-contained under `server/`.** Plugin metadata is
  shared across Claude Code and Codex, but `plugins/psc/.mcp.json` launches the servers with
  `uv tool run --from git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server`.
  Do not depend on `CLAUDE_PLUGIN_ROOT`, Codex-specific root variables, or
  repo-root `data/` paths at runtime. Anything the MCP server needs after uv
  installation must be package data under `server/psc_mcp/data/`.
- **`models.py` follows PSI/J shapes** (JobSpec/ResourceSpec/JobAttributes/
  JobState). Describe work in CPU terms (nodes / processes_per_node ranks /
  cpu_cores_per_process threads / memory); `gpus` + `gpu_type` are an optional
  extension (GPU/GPU-shared partitions only). Deviations are listed at the
  bottom of `IRI_CHECKLIST.md`.
- Bias to simple and maintainable. No new runtime dependencies without a strong
  reason (current set: mcp, remotemanager, httpx, numpy). Python ≥ 3.10.

## Cluster facts

- SSH destination comes from `~/.psc/config.json` (`ssh.host`, default
  `bridges2.psc.edu`). Key-based auth only — the MCP server cannot answer
  password prompts.
- Scheduler is **Slurm** (sbatch/squeue/sacct/scancel/sinfo). Nodes are
  **x86_64 AMD EPYC 7742**.
- **Every job needs `--account <allocationID>`** (e.g. `abc000000p`). A default
  lives in config (`account` / `PSC_ACCOUNT`) and is injected by `compute.py`
  when a JobSpec omits one. Allocation/SU balance is checked with the
  `projects` command.
- Partitions: `RM` (full CPU nodes), `RM-shared` (default, fractional-node),
  `RM-512` (large-memory RM), `EM` (4 TB Extreme Memory), `GPU`/`GPU-shared`
  (H100-80, L40S-48, V100-32, V100-16 — requested with `--gpus` and
  `resources.gpu_type`). Default wall time 1h; RM/GPU max 48h, EM max 120h.
- Storage: `$HOME` (`/jet/home/<username>`, 25 GB quota), `$PROJECT`
  (`/ocean/projects/<group>/<username>`, allocation-dependent quota, persistent),
  `$LOCAL` (node-local NVMe scratch, deleted at job end), `$RAMDISK`
  (in-memory, lost at job end). Home and Ocean are purged 3 months after the
  allocation expires. Large transfers go through `data.bridges2.psc.edu` (DTNs).

## Documentation search (RAG)

The docs source is **`server/psc_mcp/data/psc_guide.md`** — an *original*, plain-language
guide to Bridges-2 written for users working through the agent (facts in our own words,
not a copy of the vendor manual, so the index is freely distributable). It
deliberately omits generic HPC/compiler background and anything the agent can read
live (`sinfo`/`sacct`/`module avail`/`projects`); keep it that way when editing.
`rag/ingest.py` chunks it by markdown heading into `server/psc_mcp/data/docs_index/chunks.json`
(section text + breadcrumbs, also the BM25 corpus). The guide and the index are
both committed as package data so `uv tool run --from ...#subdirectory=server`
installs a self-contained MCP runtime.

Bridges-2 has no PSC-reachable shared embedding endpoint, so the committed
index is **BM25 keyword search only** by default. `EMBED_BASE_URL` / `EMBED_MODEL`
in `config.py` are empty constants; set them to a reachable OpenAI-compatible
`/v1/embeddings` endpoint (plus an API key via `PSC_EMBED_API_KEY` /
`embedding.api_key`) to enable semantic search, then rebuild the index so
`embeddings.npy` is generated (vectors aligned row-for-row to `chunks.json`).

**Do not make model or base_url user-configurable at query time.** A committed
`embeddings.npy` is tied to whatever model produced it; switching models without
re-ingesting silently produces garbage cosine similarity. If the model or
endpoint ever changes, update the constants, re-run ingest, and commit the new
`embeddings.npy`. `rag/embed.py` is the only file that knows the API dialect.

**To rebuild the index** (after editing the guide): `python -m
psc_mcp.rag.ingest` (add `--no-embed` to force a keyword-only index, or omit it
to compute embeddings when an endpoint is configured + reachable + an API key
is set). Commit the regenerated `chunks.json` (+ `embeddings.npy` if produced).

## Development workflow

```bash
cd server
python3 -m venv .venv && .venv/bin/pip install -e .   # or just use ./run.sh
./run.sh psc_mcp.doctor              # validate config, SSH, Slurm, embedding, index
.venv/bin/python tests/smoke.py      # live read-only test over MCP stdio
.venv/bin/python tests/smoke.py --job   # + submits a real ~5-min CPU job
.venv/bin/python -m psc_mcp.rag.ingest  # rebuild docs index from packaged guide
```

- The smoke tests need working cluster access (and a valid allocation);
  `--job` consumes a (tiny) allocation. Run the read-only test for most changes;
  run `--job` when touching `compute.py`, `middleware.py`, or `models.py`.
- Validate the install-path runtime with:
  `uv tool run --quiet --from ./server psc-doctor`. The marketplace runtime
  uses the same package boundary, but from GitHub `main`.
- Test the plugin in Claude Code:
  `/plugin marketplace add <repo-path>` → `/plugin install psc@psc-marketplace`.
- Test the plugin in Codex:
  `codex plugin marketplace add <repo-path>` → open `/plugins` and install `psc`.
- User settings live in `~/.psc/config.json` (may contain an embedding API
  key — never commit it, never echo the key). The `psc-configuring` skill
  documents the schema.

## Repository map

```
.claude-plugin/         Claude Code marketplace manifest
.agents/plugins/        Codex marketplace manifest
plugins/psc/            actual plugin payload for both Claude Code and Codex
  .claude-plugin/       Claude Code plugin manifest
  .codex-plugin/        Codex plugin manifest
  .mcp.json             shared MCP launch config (uv tool run from main)
  skills/               psc-configuring, psc-submitting-jobs,
                        psc-monitoring-jobs, psc-reference, psc-demo
IRI_CHECKLIST.md        API coverage tracker — keep in sync with hpc_server.py
server/psc_mcp/
  data/                 packaged guide, static facts, and docs_index
  middleware.py         SSH layer — the only place that talks to the cluster
  models.py             PSI/J-style schemas + Slurm state normalization
  compute.py            JobSpec → sbatch, sacct/squeue parsing, account fallback
  hpc_server.py          psc-hpc MCP tools (IRI-grouped)
  docs_server.py         psc-docs MCP tools
  rag/                  embed client / index store / markdown ingest pipeline
  doctor.py             health checks (python -m psc_mcp.doctor)
  serving.py            shared CLI entry point
```

Skill names are machine-prefixed so both this and other HPC-facility plugins
can be installed at once without skill-name collisions.
