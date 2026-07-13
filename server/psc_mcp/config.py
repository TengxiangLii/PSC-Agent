"""Configuration for the psc MCP servers.

Settings come from, in order of precedence:
  1. Environment variables (PSC_*)
  2. The user config file ~/.psc/config.json (path override: PSC_CONFIG)
  3. Defaults

The config file is created with the help of the `configuring` skill:

    {
      "ssh": {"host": "bridges2.psc.edu"},
      "account": "abc000000p",
      "embedding": {"base_url": "...", "model": "...", "api_key": "..."}
    }

`ssh.host` is an alias from ~/.ssh/config or a plain user@hostname; key-based
auth is assumed (no credentials are stored here). `account` is the default
Slurm allocation ID (e.g. abc000000p) charged for jobs that don't set one
explicitly.

Documentation search ships as a BM25 keyword index by default: Bridges-2 has
no PSC-reachable shared embedding endpoint. EMBED_BASE_URL / EMBED_MODEL are
overridable constants — point them at an embedding endpoint and rebuild the
index (rag.ingest) to enable semantic search.
"""
import json
import os
from contextlib import ExitStack
from functools import lru_cache
from importlib import resources
from pathlib import Path

CONFIG_PATH = Path(os.environ.get("PSC_CONFIG", "~/.psc/config.json")).expanduser()


def _file_config() -> dict:
    """The parsed config file, or {} if absent. Raises on malformed JSON."""
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        raise RuntimeError(f"Malformed config file {CONFIG_PATH}: {e}") from e


def ssh_host() -> str:
    """SSH destination for the Bridges-2 login node (`bridges2.psc.edu`)."""
    return (os.environ.get("PSC_HOST")
            or _file_config().get("ssh", {}).get("host")
            or "bridges2.psc.edu")


def default_account() -> str | None:
    """Default Slurm allocation ID (e.g. `abc000000p`) for jobs that omit
    `--account`. Bridges-2 requires it; override via `PSC_ACCOUNT`.
    """
    return (os.environ.get("PSC_ACCOUNT")
            or _file_config().get("account")
            or None)


# --- Embedding endpoint -----------------------------------------------------
# Bridges-2 ships a BM25-only docs index (no embeddings.npy): there is no
# PSC-reachable shared embedding endpoint. These constants are empty, so docs
# search uses keyword matching. To enable semantic search, set them to a
# reachable endpoint + model and rebuild the index with
# `python -m psc_mcp.rag.ingest` (a committed embeddings.npy is tied to the
# exact model, so the model must not change between ingest and query time).

EMBED_BASE_URL = ""
EMBED_MODEL = ""


def embed_api_key() -> str:
    """API key for the embedding endpoint (the only user-configurable embedding setting).

    Resolved in order: PSC_EMBED_API_KEY, then RCCS_EMBED_API_KEY (a shared
    fallback for users running several R-CCS-family plugins), then
    embedding.api_key in the config file. Empty string means no auth header is
    sent — and with no configured endpoint, docs search stays on BM25.
    """
    file = _file_config().get("embedding", {})
    return (os.environ.get("PSC_EMBED_API_KEY")
            or os.environ.get("RCCS_EMBED_API_KEY")
            or file.get("api_key") or "")


# --- Static data ------------------------------------------------------------

_RESOURCE_STACK = ExitStack()


def _bundled_data_dir() -> Path:
    """Filesystem path to package data, including zip-safe extraction fallback."""
    data = resources.files("psc_mcp") / "data"
    return _RESOURCE_STACK.enter_context(resources.as_file(data))


_DATA_DIR = _bundled_data_dir()

DOCS_INDEX_DIR = Path(os.environ.get("PSC_DOCS_INDEX", _DATA_DIR / "docs_index"))
# The documentation source is our own original packaged guide — facts in our own
# words, not a copy of the vendor User Guide — so it is committed and the index
# can be freely distributed. `rag.ingest` chunks it by heading.
DOCS_SOURCE = Path(os.environ.get("PSC_DOCS_SOURCE", _DATA_DIR / "psc_guide.md"))
DOCS_SITE_BASE = "https://www.psc.edu/resources/bridges-2/user-guide/"


@lru_cache(maxsize=1)
def load_cluster_config() -> dict:
    """Load the static Bridges-2 description (partitions, modules, storage)."""
    path = Path(os.environ.get("PSC_CLUSTER_CONFIG", _DATA_DIR / "psc_config.json"))
    with open(path) as f:
        return json.load(f)
