# Configuration

Glowfin is configured from three sources, highest precedence first:

1. Environment variables (and a `.env` file).
2. A `.glowfin.toml` file: project-local, or `~/.glowfin/config.toml` globally.
3. Built-in defaults.

Copy the example files to get started:

```bash
cp .env.example .env
cp .glowfin.toml.example .glowfin.toml
```

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GROQ_API_KEY` | none | Required for the default Groq backend. |
| `ANTHROPIC_API_KEY` | none | Required when `llm_backend = "anthropic"`. |
| `OPENAI_API_KEY` | none | Required when `llm_backend = "openai"`. |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Used when `llm_backend = "ollama"`. |
| `GLOWFIN_DATA_DIR` | `~/.glowfin` | Where all indexes are stored on disk. |
| `GLOWFIN_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR`. |
| `GLOWFIN_API_TOKEN` | none | Require this token on every API call of `glowfin serve`. Set it whenever the server listens on a network address. |
| `HF_HOME` | `~/.cache/huggingface` | Where the local model files are cached (standard Hugging Face location). |

The names used before the rename to Glowfin (`REPOLENS_DATA_DIR`, `REPOLENS_LOG_LEVEL`,
`.repolens.toml`, `.repolensignore`, `~/.repolens`) are still read when the new ones are absent.

## `.glowfin.toml`

### `[index]`

| Key | Default | Purpose |
|---|---|---|
| `languages` | python, go, javascript, typescript, rust, c, cpp, java | Languages parsed by tree-sitter; others are skipped. |
| `embedding_model` | `jinaai/jina-embeddings-v2-base-code` | Code-aware embedding model, run locally with ONNX Runtime. Any Hugging Face repo with `onnx/model.onnx` and `tokenizer.json` works (pin with `org/model@<commit>`). Changing it requires re-indexing. |
| `max_chunk_tokens` | `512` | Soft cap before the chunker sub-splits a symbol. |
| `chunk_overlap_tokens` | `64` | Overlap between sub-chunks of a large symbol. |
| `ignore_file` | `.glowfinignore` | Gitignore-style patterns applied before parsing. |

### `[retrieval]`

| Key | Default | Purpose |
|---|---|---|
| `top_k_dense` | `20` | Candidates from the dense vector index. |
| `top_k_bm25` | `20` | Candidates from the BM25 keyword index. |
| `top_k_rerank` | `8` | Candidates kept after cross-encoder reranking. |
| `graph_expansion_hops` | `1` | Caller/callee hops added around each chunk. |
| `max_context_tokens` | `3000` | Upper bound on code sent to the LLM per question. |

### `[generation]`

| Key | Default | Purpose |
|---|---|---|
| `llm_backend` | `groq` | `groq` / `anthropic` / `openai` / `ollama`. |
| `llm_model` | `openai/gpt-oss-120b` | Model id for the selected backend. |
| `max_answer_tokens` | `2048` | Maximum tokens per generated answer. |
| `max_retries` | `2` | Regenerations allowed when citation validation fails. |
| `grounding_threshold` | `0.5` | Answers scoring below this are flagged as low grounding. |
| `redact_secrets` | `true` | Mask API keys, tokens and private keys in code before it is sent to a hosted LLM (never applied to Ollama). |

### `[drift]`

| Key | Default | Purpose |
|---|---|---|
| `ci_mode` | `false` | `glowfin drift --ci` exits non-zero on contradictions. |
| `severity_threshold` | `low` | Minimum severity reported: `low` / `medium` / `high`. |

### `[server]`

| Key | Default | Purpose |
|---|---|---|
| `allowed_hosts` | `[]` | Extra `Host` names accepted by `glowfin serve` (localhost is always accepted). |
| `allowed_origins` | `[]` | Browser origins allowed to call the API from a separately hosted frontend. |

By default the server only answers requests from this machine's own web app: other web pages
can't call it, and DNS-rebinding tricks are refused.

## Ignoring files

`.glowfinignore` uses gitignore syntax and is applied **before** any file is read. Sensible
defaults (`vendor/`, `node_modules/`, generated protobuf, `dist/`, …) ship out of the box.
