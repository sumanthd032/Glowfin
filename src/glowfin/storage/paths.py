"""On-disk layout for Glowfin data.

Everything lives under ``data_dir`` (default ``~/.glowfin``). Per-repo artefacts are grouped
under ``repos/<repo_id>/`` so a repo can be deleted by removing one directory::

    <data_dir>/
      metadata.db                 # SQLite: repos + files tables (all repos)
      cache/embeddings/           # DiskCache: content-addressed embedding vectors
      repos/<repo_id>/
        lancedb/                  # LanceDB table: chunks, vectors, full-text index
        symbols.db                # SQLite: definitions, call sites, imports per file
        repomap.json              # ranked files and their key definitions
"""

from __future__ import annotations

from pathlib import Path


def data_root(data_dir: str | Path) -> Path:
    return Path(data_dir).expanduser()


def metadata_db_path(data_dir: str | Path) -> Path:
    return data_root(data_dir) / "metadata.db"


def embedding_cache_dir(data_dir: str | Path) -> Path:
    return data_root(data_dir) / "cache"


def repo_dir(data_dir: str | Path, repo_id: str) -> Path:
    return data_root(data_dir) / "repos" / repo_id


def lancedb_path(data_dir: str | Path, repo_id: str) -> Path:
    return repo_dir(data_dir, repo_id) / "lancedb"


def symbols_db_path(data_dir: str | Path, repo_id: str) -> Path:
    return repo_dir(data_dir, repo_id) / "symbols.db"


def repomap_path(data_dir: str | Path, repo_id: str) -> Path:
    return repo_dir(data_dir, repo_id) / "repomap.json"


def legacy_index_files(data_dir: str | Path, repo_id: str) -> list[Path]:
    """Files written by index format 1 (pickled BM25, call graph), removed on rebuild."""
    return [repo_dir(data_dir, repo_id) / name for name in ("bm25.pkl", "graph.db")]


def data_fingerprint(data_dir: str | Path) -> str:
    """A short id for a data directory, so a CLI can tell whether a running server uses the same
    indexes without the server revealing the path."""
    import hashlib

    resolved = str(data_root(data_dir).resolve())
    return hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:16]
