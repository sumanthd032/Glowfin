# Changelog

All notable changes to RepoLens are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- The package ships a `py.typed` marker, so type checkers pick up RepoLens' inline annotations.
- Code of conduct, security policy, and issue / pull-request templates.

### Changed
- The nightly self-index check reports a skip instead of failing when the LLM provider is
  unreachable or rejects the API key; indexing and retrieval are still verified.
- The release workflow refuses to publish when the git tag and `pyproject.toml` version differ.

### Fixed
- `repolens ask` and drift detection failed on a fresh install with "The language model is
  currently unavailable": Groq retired the default model `llama-3.3-70b-versatile`. The default
  is now `openai/gpt-oss-120b`.
- A retired or unknown model now produces a message telling you to set `llm_model` (new
  `llm_model_unavailable` error type) instead of a generic "please try again", and a rejected
  API key is reported as such.
- `repolens ask` exits with status 1 when no answer could be produced.
- A failed HyDE expansion no longer prints a full traceback; use `--verbose` to see it.
- CLI messages containing square brackets (such as `[generation]`) were swallowed by Rich markup.

## [0.1.2]

### Fixed
- `DELETE /api/repos/{id}` crashed `repolens serve` on startup: FastAPI resolved its `-> None`
  return annotation to a truthy `response_model`, which fails an internal assertion for a
  204 status code. The route now passes `response_model=None` explicitly.
- Unexpected CLI errors (e.g. the crash above, or any other unhandled exception) were dumped
  as a full Rich traceback exposing internal file paths. The CLI now catches them at the
  entry point and prints a one-line `<ErrorType>: <message>` summary; the full traceback is
  still available via `--verbose` or `REPOLENS_LOG_LEVEL=DEBUG`.
- `repolens drift` and `GET /drift/stream` did not translate LLM backend failures (missing
  API key, rate limits) into a friendly message the way `ask` already did, so they could
  crash with a raw provider exception instead of a clear one-liner.
- An empty `ANTHROPIC_API_KEY` (or other backend key) environment variable is now treated as
  missing rather than passed to the provider SDK as an empty credential.
- `uv sync` (editable install, no built frontend) failed with `FileNotFoundError` because the
  wheel config required `src/repolens/static/`. Switched to hatch `artifacts`, which still bakes
  the built SPA into published sdists/wheels but doesn't error when it's absent locally.

## [0.1.1]

### Fixed
- LLM backend failures (missing API key, provider rate-limits such as Groq 429) now surface as
  a structured `error` event on the ask stream (`rate_limited` / `llm_unconfigured` /
  `llm_error`) and a `502` with a clear message on the drift endpoint, instead of an unhandled
  500 with a stack trace.

## [0.1.0]

### Added
- Monorepo scaffolding, configuration, and tooling.
- Ingestion: git walker, tree-sitter parser, semantic chunker, symbol graph, code embedder,
  BM25 indexer.
- Storage: LanceDB vector store, SQLite metadata store, symbol-graph store, and the wired
  end-to-end indexing pipeline.
- Retrieval: HyDE hybrid (dense + BM25) search with RRF fusion, cross-encoder reranking, and
  caller/callee graph expansion.
- Generation: Groq / OpenAI / Anthropic / Ollama backends, the grounded prompt, citation
  validator, and NLI grounding scorer.
- Drift detection: claim extractor, NLI checker, and markdown/JSON reporter with a `--ci` mode.
- FastAPI server with SSE endpoints, a typer CLI (`index` / `ask` / `drift` / `serve`), and the
  Observatory web UI (streaming chat, grounding ring, drift report).
- CI/CD workflows, multi-stage Docker build, documentation, and an evaluation harness.

[Unreleased]: https://github.com/sumanthd032/RepoLens/compare/v0.1.2...HEAD
[0.1.2]: https://github.com/sumanthd032/RepoLens/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/sumanthd032/RepoLens/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/sumanthd032/RepoLens/releases/tag/v0.1.0
