# PSCAgent

Claude Code and Codex plugin for the **PSC Bridges-2** supercomputer — submit and monitor Slurm jobs, manage files on the cluster, and search the built-in Bridges-2 guide, all from the agent.

Bridges-2 is a heterogeneous, CPU-first system: the RM and RM-shared partitions are the workhorse regular-memory nodes, with GPU and Extreme-Memory (EM) partitions as alternate modes for specialized work.

## Install

### Prerequisite: uv

The plugin starts its MCP servers with `uv tool run` from this repository's
`main` branch, so `uv` must be installed and available on your PATH before
Claude Code or Codex starts the plugin.

Common install options:

```bash
brew install uv
```

or:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

After installing uv, restart Claude Code or Codex so the plugin process inherits
the updated PATH.

### Claude Code

Install in Claude Code:

```
/plugin marketplace add TengxiangLii/PSC-Agent
/plugin install psc@psc-marketplace
/reload-plugins
```

### Codex

Install in Codex:

```
codex plugin marketplace add TengxiangLii/PSC-Agent
```

Then open `/plugins`, install `psc`, start a new thread, and run
`/psc-demo` to verify the connection end-to-end.

## Configuration

Settings live in `~/.psc/config.json`:

```json
{
  "ssh": {"host": "bridges2.psc.edu"},
  "account": "abc000000p"
}
```

- `ssh.host` is a `~/.ssh/config` alias or `user@hostname` (key-based auth required) — defaults to `bridges2.psc.edu`. The env var `PSC_HOST` overrides the file.
- `account` is your allocation ID (e.g. `abc000000p`), required for job execution. A JobSpec can override it per job. `PSC_ACCOUNT` overrides the file.

Docs search is keyword-based (BM25) — no embedding key is needed. Semantic search can be enabled later by configuring an embedding endpoint.
