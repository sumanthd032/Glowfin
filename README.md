<div align="center">

# Glowfin

**Ask any repository how it actually works, and get answers grounded in the real code.**

[![CI](https://img.shields.io/github/actions/workflow/status/sumanthd032/RepoLens/ci.yml?branch=main&label=CI)](https://github.com/sumanthd032/RepoLens/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/glowfin)](https://pypi.org/project/glowfin/)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Website](https://sumanthd032.github.io/RepoLens/) ·
[Quickstart](docs/quickstart.md) ·
[Docs](docs/index.md) ·
[Changelog](CHANGELOG.md) ·
[Contributing](CONTRIBUTING.md)

</div>

---

Glowfin is a **local-first RAG engine** for OSS contributors. It answers questions about any
repository using only the checked-out code: every answer sentence cites a `file:line-range`
span, every citation is re-verified against the file on disk, and a per-answer **grounding score**
tells you how well the answer is supported. It also detects where **documentation has drifted**
from the code.

> Glowfin was called **RepoLens** (`pip install repolens-rag`) before 0.2. Your existing config,
> ignore files and indexes keep working, and the `repolens` command still runs for now.

## Why Glowfin

- **Grounded, not guessed.** Answers cite verifiable `file:line` spans. If the code doesn't
  contain the answer, Glowfin says so instead of hallucinating from model memory.
- **Code-native retrieval.** Source is parsed with tree-sitter into semantic units, embedded
  locally with their file and enclosing definition, and found by meaning, exact words (BM25),
  exact symbol names and quoted text (a route, an error message, a flag) at once, then reranked,
  with callers and callees resolved through imports.
  Docs and config files are indexed too, for "how do I run this" questions.
- **Find your way around.** Code tours walk through a feature stop by stop, with verified
  notes, and export to VS Code's CodeTour or Markdown. Call-flow and module diagrams come
  straight from the index, with no LLM, and render as Mermaid on GitHub.
- **Doc-drift detection.** Finds documentation that no longer matches the code: names, commands,
  flags, files and environment variables that are gone, documented defaults that differ, and
  statements the code contradicts. The first two need no LLM at all; a GitHub Action runs it on
  pull requests.
- **For coding agents too.** `glowfin mcp` gives Claude Code, Cursor, VS Code and other MCP
  clients the same search, definitions with their call sites, checked answers, fact-checks and
  drift report as tools. Search and lookup are local and cost no tokens.

## Quick install

```bash
pip install glowfin
export GROQ_API_KEY=gsk_...         # free key: https://console.groq.com/keys
```

Or run it fully containerised:

```bash
GROQ_API_KEY=gsk_... docker compose up   # then open http://localhost:8000
```

## Quickstart

```bash
glowfin index ./path/to/repo      # index a folder (or a clone URL)
cd ./path/to/repo
glowfin ask "how does routing work?"   # the repository is found from the current folder
glowfin chat                      # a conversation, with follow-up questions
glowfin tour "how a request is authenticated"   # the code behind a feature, in reading order
glowfin diagram handle_request    # its callers and callees, as a tree or Mermaid
glowfin issue https://github.com/org/repo/issues/123   # the code an issue is about, and its tests
glowfin drift .                   # find stale documentation
claude mcp add glowfin -- glowfin mcp   # let Claude Code (or any MCP client) use it
glowfin serve                     # launch the web app at http://localhost:8000
glowfin doctor                    # check the setup when something doesn't work
```

See the [Quickstart guide](docs/quickstart.md) for the full walkthrough.

Use `--ci` with `glowfin drift` to exit non-zero when docs are stale or contradict the code,
or use the GitHub Action; see [Documentation drift](docs/drift.md).

## What it supports

| | |
|---|---|
| **Languages** | Python, Go, JavaScript, TypeScript, Rust, C, C++, Java, Ruby, PHP, C#, Kotlin, Swift, Bash, SQL, plus docs, config and build files and notebooks |
| **LLM backends** | Groq (default, free tier) · Anthropic · OpenAI · any OpenAI-compatible server (Gemini, OpenRouter, LM Studio, vLLM) · Ollama (fully local) |
| **Runs locally** | embeddings, BM25, reranking, NLI grounding, diagrams, all indexes (`~/.glowfin/`) |
| **Interfaces** | CLI · web app (`glowfin serve`) · MCP server for coding agents (`glowfin mcp`) · REST + SSE API · GitHub Action · Docker |

Only the LLM call leaves your machine, and with Ollama nothing does. The local models are
downloaded from Hugging Face on first use. Backend and retrieval settings are documented in
[Configuration](docs/configuration.md).

## Architecture

```
Browser (React)
    │  HTTP ↓   ↑ SSE
FastAPI server
    ├── Ingestion   git walker → tree-sitter / doc splitter → chunker → embedder + full-text
    │               + symbol table + repo map → storage (incremental: changed files only)
    ├── Retrieval   question router → dense + BM25 + symbol names → RRF → graph neighbours
    │               → reranker
    ├── Generation  chunks → grounded prompt → LLM → citation validator → grounding scorer
    ├── Explore     tours: stops in reading order → verified notes · diagrams: symbol table
    ├── Agents      MCP server on stdio: the same search, symbols, answers and drift as tools
    └── Drift       docs → statements → stale names + documented values (no LLM)
                    → LLM judge (cached) → Markdown / JSON / SARIF / annotations
```

Full details in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Documentation

- [Quickstart](docs/quickstart.md)
- [Documentation drift](docs/drift.md)
- [Coding agents (MCP)](docs/mcp.md)
- [GitHub bot](docs/github-bot.md)
- [Configuration](docs/configuration.md)
- [API reference](docs/api-reference.md)
- [Architecture](docs/ARCHITECTURE.md)

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) covers the
dev setup (`uv` + Node), the quality gates CI runs, and the commit convention. Please follow the
[Code of Conduct](CODE_OF_CONDUCT.md).

Found a security issue? Please report it privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
