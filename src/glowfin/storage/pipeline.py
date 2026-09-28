"""Indexing pipeline.

:class:`IndexingPipeline` ties the whole index-time flow together::

    walker → parser → chunker → symbol graph
                              ↘ embedder → vector store
                              ↘ BM25 index
           → metadata store (repo + per-file stats)

It is the single entry point the CLI (``glowfin index``) and the API (``POST /api/repos``)
call to index a repository. An optional progress callback makes it drivable by the SSE
progress endpoint (``GET /api/repos/{id}/index``).
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from git import GitError, Repo

from glowfin.config import Config, get_config
from glowfin.ingestion.bm25 import BM25Indexer
from glowfin.ingestion.chunker import IndexChunk, SemanticChunker
from glowfin.ingestion.embedder import CodeEmbedder
from glowfin.ingestion.graph import SymbolGraphBuilder
from glowfin.ingestion.parser import TreeSitterParser
from glowfin.ingestion.walker import GitWalker
from glowfin.storage.graph import GraphStore
from glowfin.storage.metadata import MetadataStore
from glowfin.storage.paths import bm25_path, embedding_cache_dir
from glowfin.storage.vector import VectorStore
from glowfin.utils.cache import DiskCache
from glowfin.utils.logger import get_logger

logger = get_logger("storage.pipeline")


@dataclass
class IndexProgress:
    """A progress update emitted during indexing."""

    stage: str  # "walk" | "embed" | "store" | "graph" | "done"
    message: str = ""
    current: int = 0
    total: int = 0


@dataclass
class IndexResult:
    """Summary returned after indexing completes."""

    repo_id: str
    name: str
    num_files: int
    num_chunks: int
    languages: list[str]
    head_sha: str | None


ProgressCallback = Callable[[IndexProgress], None]


class IndexingPipeline:
    """Runs and persists the full ingestion pipeline for a repository."""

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

    def index(
        self,
        repo_path: str | Path,
        repo_id: str | None = None,
        name: str | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> IndexResult:
        """Index ``repo_path`` end to end, persisting all artefacts to disk.

        Indexing a path that is already indexed rebuilds that repo in place (same id, same
        conversations and drift history) instead of registering a duplicate.
        """
        root = Path(repo_path).expanduser().resolve()
        if repo_id is None:
            existing = self.metadata.find_repo_by_source(str(root))
            repo_id = existing.id if existing else str(uuid.uuid4())
            name = name or (existing.name if existing else None)
        name = name or root.name
        progress = on_progress or (lambda _e: None)

        self.metadata.upsert_repo(repo_id, name, str(root), status="indexing")
        try:
            return self._run(root, repo_id, name, progress)
        except Exception as exc:
            logger.error("Indexing failed for %s: %s", root, exc)
            logger.debug("Indexing failure detail for %s", root, exc_info=True)
            self.metadata.update_status(repo_id, "error", error=str(exc))
            raise

    def _run(self, root: Path, repo_id: str, name: str, progress: ProgressCallback) -> IndexResult:
        languages = set(self.config.index.languages)
        walker = GitWalker(root, languages=languages)

        all_chunks: list[IndexChunk] = []
        file_stats: list[tuple[str, str, int, str]] = []  # (path, language, n_chunks, hash)
        seen_languages: set[str] = set()

        progress(IndexProgress(stage="walk", message="Scanning repository"))
        for walked in walker.walk():
            parsed = self.parser.parse(walked.path, walked.content, walked.language)
            chunks = self.chunker.chunk_all(parsed)
            all_chunks.extend(chunks)
            seen_languages.add(walked.language)
            content_hash = hashlib.sha256(walked.content.encode("utf-8")).hexdigest()
            file_stats.append((walked.path, walked.language, len(chunks), content_hash))
            progress(IndexProgress(stage="walk", message=walked.path, current=len(file_stats)))

        if not all_chunks:
            # Still run every step below: a rebuild must clear what the previous build stored.
            logger.warning("No indexable chunks found in %s", root)

        # Embed + persist vectors. A rebuild starts from an empty table so chunks of deleted or
        # changed code don't linger next to the new ones.
        progress(IndexProgress(stage="embed", message="Embedding chunks", total=len(all_chunks)))
        embeddings = self.embedder.embed(all_chunks)
        progress(IndexProgress(stage="store", message="Writing vector store"))
        vectors = VectorStore(repo_id, self.data_dir)
        vectors.reset()
        vectors.upsert(all_chunks, embeddings)

        # BM25 index.
        bm25 = BM25Indexer()
        bm25.build(all_chunks)
        bm25.save(bm25_path(self.data_dir, repo_id))

        # Symbol graph.
        progress(IndexProgress(stage="graph", message="Building symbol graph"))
        graph = SymbolGraphBuilder().build(all_chunks)
        GraphStore(repo_id, self.data_dir).save(graph)

        # File-level metadata.
        self.metadata.clear_files(repo_id)
        for path, language, n_chunks, content_hash in file_stats:
            self.metadata.upsert_file(repo_id, path, language, n_chunks, content_hash)

        head_sha = self._head_sha(root)
        languages_sorted = sorted(seen_languages)
        self.metadata.update_stats(
            repo_id, len(file_stats), len(all_chunks), languages_sorted, head_sha
        )
        self.metadata.update_status(repo_id, "ready")
        self._mark_indexed(repo_id)

        progress(IndexProgress(stage="done", message="Indexing complete", total=len(all_chunks)))
        logger.info(
            "Indexed %s: %d files, %d chunks, %d graph edges",
            name,
            len(file_stats),
            len(all_chunks),
            graph.number_of_edges(),
        )
        return IndexResult(
            repo_id, name, len(file_stats), len(all_chunks), languages_sorted, head_sha
        )

    def _mark_indexed(self, repo_id: str) -> None:
        from glowfin.models import embedder_fingerprint

        self.metadata.mark_indexed(repo_id, embedder_fingerprint(self.config.index.embedding_model))

    @staticmethod
    def _head_sha(root: Path) -> str | None:
        try:
            return Repo(root).head.commit.hexsha
        except (GitError, ValueError):
            return None
