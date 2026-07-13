---
name: psc-configuring
description: Use when the user wants to set up, configure, or troubleshoot the PSC Bridges-2 agent — SSH access to the Bridges-2 login node (bridges2.psc.edu), the default allocation ID, or the ~/.psc/config.json file. Also use when psc tools fail with connection or allocation errors.
---

# Configuring the PSC Bridges-2 agent

Settings live in `~/.psc/config.json` (env vars `PSC_HOST` / `PSC_ACCOUNT`
override the file; `PSC_CONFIG` overrides the file's path):

```json
{
  "ssh": {"host": "bridges2.psc.edu"},
  "account": "abc000000p"
}
```

## Guided setup — interview the user, then write the file

Read the existing `~/.psc/config.json` first (if any) and only ask about
what's missing or being changed.

1. **SSH** — ask how they reach the Bridges-2 login node:
   - An alias in `~/.ssh/config` (recommended) → `"host": "<alias>"`.
   - Otherwise username + hostname → `"host": "user@bridges2.psc.edu"`,
     and offer to add a proper alias block to `~/.ssh/config` instead.
     (Data transfers use the separate `data.bridges2.psc.edu` DTNs — not
     needed here, only for large file movement.)
   - Verify with: `ssh -o BatchMode=yes <host> 'echo ok'` (BatchMode matters —
     the MCP server cannot answer password or MFA prompts; key-based auth is
     required. Register the public key through the PSC portal / ACCESS
     account, not by password login: https://www.psc.edu/resources/bridges-2/user-guide/).
2. **Default allocation** — Bridges-2 requires `--account <allocationID>` for
   every job. Ask for the allocation's charge ID (a short code like
   `abc000000p`) and store it as `"account"`. A JobSpec can still override it
   per job. If the user isn't sure which allocation(s) they belong to, run
   `projects` (via `run_command_on_cluster`) once SSH is working — it lists
   every allocation they can charge along with remaining Service Units (SUs).
   If they belong to more than one, `change_primary_group` sets the default
   used when a job omits `--account` in a Slurm session; this skill's
   `account` setting is a separate, agent-side default and should normally
   match whichever allocation the user wants charged by default.
3. **Write the file**, then `chmod 600 ~/.psc/config.json`. It doesn't hold
   secrets today (no password or API key), but keep the permissions tight in
   case that changes.
4. **Validate** with the doctor (checks config, SSH, Slurm, docs index):
   ```bash
   uv tool run --quiet --from git+https://github.com/TengxiangLii/PSC-Agent.git@main#subdirectory=server psc-doctor
   ```
   (From a checkout of the repo: `server/run.sh psc_mcp.doctor` also works.)

## Notes

- Settings are read per-call, so an account change applies immediately; an
  SSH host change needs the psc-hpc server restarted (reconnect MCP servers
  or restart Claude Code).
- **Docs search needs no key.** Unlike some sibling HPC-agent plugins,
  Bridges-2 has no PSC-reachable shared embedding service, so the docs index
  ships as BM25 keyword search only — there's nothing to configure and no
  embedding endpoint to reach. `search_docs` works fully offline out of the
  box. (An embedding endpoint can be wired in later by a maintainer rebuilding
  the index with `rag.ingest`, but that's a development-time change, not
  something to ask the user to configure here.)
- If `psc-doctor` reports the SSH check failing with a password prompt, the
  most common cause is a public key that hasn't been registered on the PSC
  portal/ACCESS account yet, or an `~/.ssh/config` alias that doesn't specify
  `IdentityFile`/`User` correctly.
