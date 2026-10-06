"""Indexing pipeline.

:class:`IndexingPipeline` ties the index-time flow together::

    walker -> parser / document splitter -> chunker -> embedder -> chunk store (vectors + text)
                                         \\-> symbol table -> repo map
           -> metadata store (repo, per-file content hashes)

It is the single entry point the CLI (``glowfin index``) and the API (``POST /api/repos``) call.

Re-indexing is incremental: every file's content hash is compared with the one stored last time,
and only new or changed files are parsed, chunked and embedded; the chunks and symbols of changed
and deleted files are replaced. A full rebuild happens only when the index format, the embedding
model or the chunking settings changed (or when asked for). Embeddings are cached by content, so
even a rebuild only runs the model on text it hasn't seen.

An optional progress callback (with an estimated time left while embedding) drives the CLI
progress bar and the SSE endpoint ``GET /api/repos/{id}/index``.
"""

from __future__ import annotations

import bisect
import hashlib
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from git import GitError, Repo

from glowfin.config import Config, get_config
from glowfin.ingestion.chunker import IndexChunk, SemanticChunker
from glowfin.ingestion.documents import TEXT_LANGUAGES, parse_document
from glowfin.ingestion.embedder import CodeEmbedder
from glowfin.ingestion.parser import ParsedFile, TreeSitterParser
from glowfin.ingestion.walker import CODE_LANGUAGES, GitWalker, WalkedFile
from glowfin.retrieval.repomap import build_repo_map
from glowfin.storage.chunks import ChunkStore
from glowfin.storage.metadata import INDEX_FORMAT_VERSION, MetadataStore, RepoRecord
from glowfin.storage.paths import embedding_cache_dir, legacy_index_files, repomap_path
from glowfin.storage.symbols import DefRow, FileSymbols, RefRow, SymbolStore
from glowfin.utils.cache import DiskCache
from glowfin.utils.logger import get_logger

logger = get_logger("storage.pipeline")

# Part of the settings fingerprint: bump when chunk boundaries change for the same settings.
_CHUNKER_VERSION = 1


@dataclass
class IndexProgress:
    """A progress update emitted during indexing."""

    stage: str  # "scan" | "parse" | "embed" | "store" | "done"
    message: str = ""
    current: int = 0
    total: int = 0
    eta_seconds: float | None = None


@dataclass
class IndexResult:
    """Summary returned after indexing completes."""

    repo_id: str
    name: str
    num_files: int
    num_chunks: int
    languages: list[str]
    head_sha: str | None
    changed_files: int = 0
    removed_files: int = 0
    embedded_chunks: int = 0
    full_rebuild: bool = True


ProgressCallback = Callable[[IndexProgress], None]


@dataclass
class _File:
    walked: WalkedFile
    content_hash: str


class IndexingPipeline:
    """Runs and persists the ingestion pipeline for a repository."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        config: Config | None = None,
        embedder: CodeEmbedder | None = None,
    ) -> None:
        self.config = config or get_config()
        self.data_dir = Path(data_dir).expanduser() if data_dir else self.config.data_dir
        self.metadata = MetadataStore(self.data_dir)
        self.parser = TreeSitterParser()
        self.chunker = SemanticChunker(
            max_tokens=self.config.index.max_chunk_tokens,
            overlap_tokens=self.config.index.chunk_overlap_tokens,
        )
        self._embedder = embedder

    @property
    def embedder(self) -> CodeEmbedder:
        if self._embedder is None:
            self._embedder = CodeEmbedder(
                model_name=self.config.index.embedding_model,
                cache=DiskCache(embedding_cache_dir(self.data_dir), namespace="embeddings"),
            )
        return self._embedder

    def settings_fingerprint(self) -> str:
        """The chunking settings an index depends on; a change forces a full rebuild."""
        c = self.chunker
        return (
            f"chunker{_CHUNKER_VERSION}:max{c.max_tokens}:overlap{c.overlap_tokens}"
            f":merge{c.merge_tokens}:min{c.min_tokens}"
        )

    def index(
        self,
        repo_path: str | Path,
        repo_id: str | None = None,
        name: str | None = None,
        on_progress: ProgressCallback | None = None,
        *,
        full: bool = False,
    ) -> IndexResult:
        """Index ``repo_path``, updating only what changed since the last run.

        Indexing a path that is already indexed updates that repo in place (same id, same
        conversations and drift history) instead of registering a duplicate. ``full`` rebuilds
        everything from scratch.
        """
        root = Path(repo_path).expanduser().resolve()
        if repo_id is None:
            existing = self.metadata.find_repo_by_source(str(root))
            repo_id = existing.id if existing else str(uuid.uuid4())
        previous = self.metadata.get_repo(repo_id)
        # Indexing again keeps the name the repository already has.
        name = name or (previous.name if previous else None) or root.name
        progress = on_progress or (lambda _e: None)

        self.metadata.upsert_repo(repo_id, name, str(root), status="indexing")
        try:
            return self._run(root, repo_id, name, progress, full, previous)
        except Exception as exc:
            logger.error("Indexing failed for %s: %s", root, exc)
            logger.debug("Indexing failure detail for %s", root, exc_info=True)
            self.metadata.update_status(repo_id, "error", error=str(exc))
            raise

    def parse(self, walked: WalkedFile) -> ParsedFile:
        if walked.language in TEXT_LANGUAGES:
            return parse_document(walked.path, walked.content, walked.language)
        return self.parser.parse_file(walked.path, walked.content, walked.language)

    def _run(
        self,
        root: Path,
        repo_id: str,
        name: str,
        progress: ProgressCallback,
        full: bool,
        previous: RepoRecord | None,
    ) -> IndexResult:
        from glowfin.models import embedder_fingerprint

        index_cfg = self.config.index
        embedder_id = embedder_fingerprint(index_cfg.embedding_model)
        settings = self.settings_fingerprint()
        store = ChunkStore(repo_id, self.data_dir)
        symbol_store = SymbolStore(repo_id, self.data_dir)
        rebuild = (
            full
            or previous is None
            or previous.index_version != INDEX_FORMAT_VERSION
            or previous.embedder != embedder_id
            or previous.index_settings != settings
            or store.count() == 0
        )

        # 1. Scan: which files exist now, and which changed since the last index.
        progress(IndexProgress(stage="scan", message="Scanning repository"))
        walker = GitWalker(
            root,
            languages=set(index_cfg.languages),
            include_docs=index_cfg.include_docs,
            ignore_file=index_cfg.ignore_file,
        )
        current: dict[str, _File] = {}
        for walked in walker.walk():
            digest = hashlib.sha256(walked.content.encode("utf-8")).hexdigest()
            current[walked.path] = _File(walked, digest)
        known = (
            {} if rebuild else {f.path: f.content_hash for f in self.metadata.list_files(repo_id)}
        )
        changed = [p for p, f in current.items() if known.get(p) != f.content_hash]
        removed = [p for p in known if p not in current]
        if not rebuild and not changed and not removed:
            return self._finish(
                root,
                repo_id,
                name,
                current,
                store,
                progress,
                False,
                0,
                0,
                0,
                embedder_id,
                settings,
                refresh_map=False,
            )

        # 2. Parse and chunk the changed files.
        chunks: list[IndexChunk] = []
        symbols: list[FileSymbols] = []
        file_rows: list[tuple[str, str, int, str]] = []
        for i, path in enumerate(changed, start=1):
            entry = current[path]
            parsed = self.parse(entry.walked)
            file_chunks = self.chunker.chunk_file(parsed)
            chunks.extend(file_chunks)
            symbols.append(file_symbols(parsed, file_chunks))
            file_rows.append((path, entry.walked.language, len(file_chunks), entry.content_hash))
            if i % 25 == 0 or i == len(changed):
                progress(IndexProgress(stage="parse", message=path, current=i, total=len(changed)))

        # 3. Embed (only text the cache hasn't seen reaches the model).
        progress(IndexProgress(stage="embed", message="Embedding chunks", total=len(chunks)))
        started = time.monotonic()
        embedded = 0

        def on_embed(done: int, total: int) -> None:
            nonlocal embedded
            embedded = total
            elapsed = time.monotonic() - started
            eta = elapsed / done * (total - done) if done else None
            progress(
                IndexProgress(
                    stage="embed",
                    message=f"Embedding {done}/{total} new chunks",
                    current=done,
                    total=total,
                    eta_seconds=round(eta, 1) if eta is not None else None,
                )
            )

        embeddings = self.embedder.embed(chunks, on_progress=on_embed)

        # 4. Store: replace the changed files' rows, drop the removed files' rows.
        progress(IndexProgress(stage="store", message="Writing the index"))
        if rebuild:
            store.reset()
            symbol_store.reset()
            self.metadata.clear_files(repo_id)
            for legacy in legacy_index_files(self.data_dir, repo_id):
                legacy.unlink(missing_ok=True)
        else:
            store.delete_files(changed + removed)
            symbol_store.delete_files(removed)
            self.metadata.delete_files(repo_id, removed)
        store.add(chunks, embeddings)
        if not rebuild:
            store.optimize()
        symbol_store.replace_files(symbols)
        self.metadata.upsert_files(repo_id, file_rows)
        return self._finish(
            root,
            repo_id,
            name,
            current,
            store,
            progress,
            rebuild,
            len(changed),
            len(removed),
            embedded,
            embedder_id,
            settings,
            refresh_map=True,
        )

    def _finish(
        self,
        root: Path,
        repo_id: str,
        name: str,
        current: dict[str, _File],
        store: ChunkStore,
        progress: ProgressCallback,
        rebuild: bool,
        changed: int,
        removed: int,
        embedded: int,
        embedder_id: str,
        settings: str,
        *,
        refresh_map: bool,
    ) -> IndexResult:
        map_file = repomap_path(self.data_dir, repo_id)
        if refresh_map or not map_file.is_file():
            table = SymbolStore(repo_id, self.data_dir).load()
            build_repo_map(table, sorted(current)).save(map_file)

        code_languages = {f.walked.language for f in current.values()} & CODE_LANGUAGES
        languages = sorted(code_languages or {f.walked.language for f in current.values()})
        num_chunks = store.count()
        head_sha = self._head_sha(root)
        self.metadata.update_stats(repo_id, len(current), num_chunks, languages, head_sha)
        self.metadata.update_status(repo_id, "ready")
        self.metadata.mark_indexed(repo_id, embedder_id, settings)
        progress(IndexProgress(stage="done", message="Indexing complete", total=num_chunks))
        logger.info(
            "Indexed %s: %d files (%d changed, %d removed), %d chunks, %d embedded%s",
            name,
            len(current),
            changed,
            removed,
            num_chunks,
            embedded,
            " (full rebuild)" if rebuild else "",
        )
        return IndexResult(
            repo_id,
            name,
            len(current),
            num_chunks,
            languages,
            head_sha,
            changed_files=changed,
            removed_files=removed,
            embedded_chunks=embedded,
            full_rebuild=rebuild,
        )

    @staticmethod
    def _head_sha(root: Path) -> str | None:
        try:
            return Repo(root).head.commit.hexsha
        except (GitError, ValueError):
            return None


def file_symbols(parsed: ParsedFile, chunks: list[IndexChunk]) -> FileSymbols:
    """One file's definitions, call sites and imports, each tied to the chunk holding it."""
    starts = [c.start_line for c in chunks]

    def chunk_at(line: int) -> str | None:
        i = bisect.bisect_right(starts, line) - 1
        if i >= 0 and chunks[i].start_line <= line <= chunks[i].end_line:
            return chunks[i].chunk_id
        return None

    defs = [
        DefRow(
            parsed.path,
            d.name,
            d.parent,
            d.kind,
            d.start_line,
            d.end_line,
            chunk_at(d.start_line),
            d.signature,
        )
        for d in parsed.walk()
    ]
    refs = [
        RefRow(parsed.path, chunk_at(r.line), r.name, r.qualifier, r.line)
        for r in parsed.references
    ]
    imports = [(i.name, i.module, i.original) for i in parsed.imports]
    return FileSymbols(parsed.path, parsed.language, defs, refs, imports)
