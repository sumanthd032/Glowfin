"""LanceDB chunk store: vectors and full-text search in one embedded table per repository.

:class:`ChunkStore` keeps every :class:`~glowfin.ingestion.chunker.IndexChunk` with its embedding
and two search-text columns:

* ``keywords``: the chunk's header and body as identifier-aware tokens (see
  :mod:`glowfin.ingestion.keywords`), searched with BM25;
* ``names``: the tokens of its path and symbol names, searched alongside with a boost, so a
  question naming a function ranks that function's definition above its call sites.

Both use LanceDB's native full-text index, which updates incrementally: re-indexing deletes the
rows of changed files and appends their new chunks, and rows not yet folded into the index are
still searched. There is no separate keyword index file to rebuild or load.
"""

from __future__ import annotations

from dataclasses import asdict, fields
from pathlib import Path
from typing import TYPE_CHECKING, Any

import lancedb
import numpy as np

from glowfin.ingestion.chunker import IndexChunk, name_text, search_text
from glowfin.ingestion.keywords import keyword_text
from glowfin.storage.paths import lancedb_path
from glowfin.utils.logger import get_logger

if TYPE_CHECKING:
    from collections.abc import Iterable

    from lancedb.table import Table

logger = get_logger("storage.chunks")

_TABLE = "chunks"
_CHUNK_FIELDS = [f.name for f in fields(IndexChunk)]
# Boost on symbol/path names relative to the chunk text in keyword search.
NAME_BOOST = 2.0
_FTS_OPTIONS: dict[str, Any] = {
    "base_tokenizer": "whitespace",
    "lower_case": False,  # tokens are lowercased already
    "stem": True,  # English stemming: "hashed" finds "hash", "parsing" finds "parse"
    "remove_stop_words": False,
    "ascii_folding": False,
    "with_position": False,
}
_DELETE_BATCH = 200


class ChunkStore:
    """Embedded LanceDB table of one repository's chunks, vectors and search text."""

    def __init__(self, repo_id: str, data_dir: str | Path, table_name: str = _TABLE) -> None:
        self.repo_id = repo_id
        self.path = lancedb_path(data_dir, repo_id)
        self.path.mkdir(parents=True, exist_ok=True)
        self.table_name = table_name
        self._db = lancedb.connect(str(self.path))

    # --- writing ----------------------------------------------------------------------------

    def reset(self) -> None:
        """Drop all of this repo's chunks (before a full rebuild)."""
        if self.table_name in self._table_names():
            self._db.drop_table(self.table_name)

    def add(self, chunks: list[IndexChunk], embeddings: np.ndarray) -> int:
        """Append ``chunks`` with their row-aligned ``embeddings``. Returns the count."""
        if len(chunks) != len(embeddings):
            raise ValueError(
                f"chunks ({len(chunks)}) and embeddings ({len(embeddings)}) length mismatch"
            )
        if not chunks:
            return 0
        rows = [
            {
                **asdict(chunk),
                "category": chunk.category,
                "keywords": keyword_text(search_text(chunk)),
                "names": name_text(chunk),
                "vector": np.asarray(vector, dtype=np.float32).tolist(),
            }
            for chunk, vector in zip(chunks, embeddings, strict=True)
        ]
        table = self._table()
        if table is None:
            table = self._db.create_table(self.table_name, data=rows)
            for column in ("keywords", "names"):
                table.create_fts_index(column, replace=True, **_FTS_OPTIONS)
        else:
            table.add(rows)
        return len(rows)

    def delete_files(self, paths: Iterable[str]) -> None:
        """Remove every chunk of the given files."""
        table = self._table()
        if table is None:
            return
        paths = list(paths)
        for i in range(0, len(paths), _DELETE_BATCH):
            batch = paths[i : i + _DELETE_BATCH]
            table.delete(f"file_path IN ({', '.join(_quote(p) for p in batch)})")

    def optimize(self) -> None:
        """Fold appended rows into the indexes and compact deleted ones away."""
        table = self._table()
        if table is not None:
            table.optimize()

    # --- reading ----------------------------------------------------------------------------

    def search(
        self, query_embedding: np.ndarray, top_k: int = 20, *, where: str | None = None
    ) -> list[IndexChunk]:
        """The ``top_k`` chunks nearest to ``query_embedding`` (closest first)."""
        table = self._table()
        if table is None:
            return []
        vector = np.asarray(query_embedding, dtype=np.float32).reshape(-1).tolist()
        query = table.search(vector)
        if where:
            query = query.where(where, prefilter=True)
        return [self._row_to_chunk(row) for row in query.limit(top_k).to_list()]

    def search_keywords(
        self, tokens: list[str], top_k: int = 20, *, where: str | None = None
    ) -> list[IndexChunk]:
        """BM25 over the chunk text, plus boosted matches on names. Best first."""
        table = self._table()
        if table is None or not tokens:
            return []
        from lancedb.query import BooleanQuery, MatchQuery, Occur

        text = " ".join(tokens)
        query = BooleanQuery(
            [
                (Occur.SHOULD, MatchQuery(text, "keywords")),
                (Occur.SHOULD, MatchQuery(text, "names", boost=NAME_BOOST)),
            ]
        )
        search = table.search(query, query_type="fts")
        if where:
            search = search.where(where, prefilter=True)
        try:
            rows = search.limit(top_k).to_list()
        except Exception as exc:  # an index missing on an old table, an unparseable query
            logger.warning("Keyword search failed (%s); using vector search only", exc)
            return []
        return [self._row_to_chunk(row) for row in rows]

    def get_by_ids(self, chunk_ids: list[str]) -> list[IndexChunk]:
        """Fetch chunks by id, preserving the order of ``chunk_ids`` (missing ids skipped)."""
        table = self._table()
        if table is None or not chunk_ids:
            return []
        ids = list(dict.fromkeys(chunk_ids))
        quoted = ", ".join(_quote(cid) for cid in ids)
        rows = table.search().where(f"chunk_id IN ({quoted})").limit(len(ids)).to_list()
        by_id = {row["chunk_id"]: self._row_to_chunk(row) for row in rows}
        return [by_id[cid] for cid in ids if cid in by_id]

    def first_chunks(self, paths: list[str]) -> list[IndexChunk]:
        """The opening chunk of each file (module docstring, title section), in ``paths`` order."""
        table = self._table()
        if table is None or not paths:
            return []
        quoted = ", ".join(_quote(p) for p in paths)
        rows = (
            table.search()
            .where(f"file_path IN ({quoted})")
            .select([*_CHUNK_FIELDS])
            .limit(100_000)
            .to_list()
        )
        first: dict[str, dict[str, Any]] = {}
        for row in rows:
            current = first.get(row["file_path"])
            if current is None or row["start_line"] < current["start_line"]:
                first[row["file_path"]] = row
        return [self._row_to_chunk(first[p]) for p in paths if p in first]

    def count(self) -> int:
        table = self._table()
        return table.count_rows() if table is not None else 0

    def has_keyword_index(self) -> bool:
        table = self._table()
        if table is None:
            return False
        return any("keywords" in idx.columns for idx in table.list_indices())

    # --- helpers ----------------------------------------------------------------------------

    def _table(self) -> Table | None:
        if self.table_name in self._table_names():
            return self._db.open_table(self.table_name)
        return None

    def _table_names(self) -> list[str]:
        # list_tables() may return a paginated listing object; normalise to a name list.
        listing = self._db.list_tables()
        names = getattr(listing, "tables", listing)
        return list(names)

    @staticmethod
    def _row_to_chunk(row: dict[str, Any]) -> IndexChunk:
        return IndexChunk(**{name: row[name] for name in _CHUNK_FIELDS if name in row})


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
