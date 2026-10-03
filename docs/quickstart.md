# Quickstart

Get Glowfin indexing a repository and answering grounded questions in a few minutes.

## 1. Install

Glowfin needs Python 3.11+.

```bash
pip install glowfin
```

Or run it fully containerised (no Python setup needed):

```bash
GROQ_API_KEY=gsk_... docker compose up
# open http://localhost:8000
```

## 2. Configure an LLM backend

Glowfin uses **Groq** by default, a free, OpenAI-compatible hosted tier. Get a key at
[console.groq.com/keys](https://console.groq.com/keys) and export it:

```bash
export GROQ_API_KEY=gsk_...
```

To use another backend, set `llm_backend` in `.glowfin.toml` to `anthropic`, `openai`, or
`ollama` (fully local) and provide the matching key. See [Configuration](configuration.md).

!!! note "Local models stay local"
    Embeddings, reranking, and the NLI grounding model all run on your machine. The only network
    calls are to the chosen LLM backend (and none at all with Ollama).

## 3. Index a repository

```bash
glowfin index ./path/to/repo
```

This walks the repo (code plus docs and config files), parses it with tree-sitter, embeds the
chunks, and builds the full-text index, symbol table and repo map under `~/.glowfin/`. The command
prints the repo **id** you'll use to query it. Run it again after editing code: only the files that
changed are processed (`--full` rebuilds everything).

The first command that needs the local models downloads them once (`glowfin models pull` does it
up front, `glowfin models list` shows what is cached). After that Glowfin runs without network
access, apart from calls to your LLM provider. Indexing the same path again updates that repo in
place.

## 4. Ask a question

```bash
glowfin ask "how does request routing work?" --repo <id>
```

Sentences appear as soon as each has been checked: every one cites a `file:line-range` span that
is re-read from disk, and sentences that can't be verified are left out. A grounding score (and
any weakly supported sentence) and the tokens the answer cost are printed at the end. If the code
can't answer, Glowfin says so rather than guessing.

```bash
glowfin explain src/app/router.py:42 --repo <id>   # the function at that line, explained
glowfin guide --repo <id> --out GUIDE.md           # a verified tour of the repository
glowfin usage                                      # tokens used today, per model
glowfin index ./path/to/repo --ref v1.2.0          # index an older version to ask about it
```

## 5. Check for documentation drift

```bash
glowfin drift . --no-llm           # stale names and wrong defaults, no LLM needed
glowfin drift --repo <id>          # also check statements with the LLM
glowfin drift --repo <id> --ci     # exit non-zero if docs are stale or contradicted
glowfin check "Retries default to 3." --repo <id>   # fact-check one statement
```

See [Documentation drift](drift.md) for reports, pull requests and the GitHub Action.

## 6. Launch the web UI

```bash
glowfin serve
# open http://localhost:8000
```

The Observatory UI gives you repository management, streaming chat with expandable citation cards
and a grounding ring, and the drift report, all from one process on one port.

## Next steps

- [Configuration reference](configuration.md)
- [API reference](api-reference.md)
- [Architecture](ARCHITECTURE.md)
