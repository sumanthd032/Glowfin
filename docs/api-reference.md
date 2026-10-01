# API Reference

The `glowfin serve` process exposes a JSON + SSE API under `/api` and serves the web UI from `/`.
Base URL in development: `http://localhost:8000`.

## Repositories

### `POST /api/repos`

Register a repository and start background indexing.

```json
{ "path": "/abs/path/to/repo", "name": "my-repo" }
```

`path` (local directory) or `url` (clone URL) is required; `name` is optional. Returns the created
repo record (`201`).

### `GET /api/repos`

List all repositories with their status and stats.

### `GET /api/repos/{id}`

Get a single repository record. `404` if unknown.

### `DELETE /api/repos/{id}`

Remove a repository and its on-disk index (`204`).

### `GET /api/repos/{id}/index`

SSE stream of indexing progress. Stages run `scan` → `parse` → `embed` → `store` → `done`
(only changed files are parsed and embedded on a re-index). While embedding, `eta_seconds`
estimates the time left.

```
event: progress   data: {"stage": "embed", "message": "Embedding 120/480 new chunks", "current": 120, "total": 480, "eta_seconds": 96.5}
event: done        data: {"stage": "done", "message": "Indexing complete"}
```

Adding a path that is already registered (`POST /api/repos`) re-indexes it in place. Add
`"ref": "v1.2.0"` (a tag, branch or commit) with a local `path` to index that version instead of
the working tree, as its own repository.

## Ask

### `POST /api/repos/{id}/ask`

```json
{ "query": "and where is it called?", "conversation_id": "optional, to continue a conversation",
  "focus": { "file": "pkg/router.go", "line": 42 } }
```

`conversation_id` continues a conversation: the model sees the last two turns, and a short
follow-up ("and where is it called?") is searched together with the previous question. `focus`
(optional) puts the definition at that line, and the code it calls and is called by, first.

Returns an SSE stream. Progress is reported from the start, and each sentence of the answer is
sent as soon as it has been checked against the code it cites; sentences that can't be verified
are left out.

```
event: conversation data: {"id": "..."}
event: status       data: {"stage": "searching" | "reading" | "drafting" | "verifying", "message": "Reading 6 excerpts from 4 files"}
event: token        data: {"text": "The router strips trailing slashes [pkg/router.go:42-44]. "}
event: citation     data: {"file": "pkg/router.go", "start": 42, "end": 44, "symbol": "handleRoute"}
event: notice       data: {"message": "The daily limit for ... is used up, so this answer comes from ..."}
event: grounding    data: {"score": 0.94, "verdict": "high", "below_threshold": false,
                           "sentences": [{"text": "...", "score": 0.94, "label": "verified" | "weak" | "unsupported"}]}
event: usage        data: {"prompt_tokens": 2310, "cached_tokens": 1024, "completion_tokens": 140, "calls": 1, "cached_answer": false}
event: done         data: {"total_citations": 3, "dropped_sentences": 0, "cached": false}
event: error        data: {"message": "...", "type": "not_found" | "validation_failed" | "budget_exhausted" | "reindex_required" | "rate_limited" | "llm_unconfigured" | "llm_model_unavailable" | "llm_error"}
```

The same question about the same code is answered from a local cache (`cached: true`, no tokens).

Returns `409` if the repo is not `ready`, `404` if unknown, `422` for an empty query.

## Drift

### `POST /api/repos/{id}/drift`

Run drift detection and return the full report (also cached as the latest report).

```json
{
  "repo": "my-repo",
  "counts": { "contradicted": 1, "not_found": 2, "supported": 9 },
  "has_contradictions": true,
  "findings": [
    {
      "claim": "the default timeout is 30s",
      "doc_file": "README.md", "doc_line": 42,
      "status": "contradicted", "score": 0.81,
      "code_file": "pkg/config.go", "code_start": 17, "code_end": 17,
      "code_symbol": "defaultTimeout", "code_excerpt": "const defaultTimeout = 10 * time.Second"
    }
  ]
}
```

### `GET /api/repos/{id}/drift/latest`

Return the most recent drift report. `404` if no check has been run.

### `GET /api/repos/{id}/drift/stream`

SSE stream of drift progress, ending with a `done` event carrying the full report.
