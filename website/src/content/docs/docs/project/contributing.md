---
title: Contributing
description: Set up a development checkout, the quality gates, and how changes are reviewed.
sidebar:
  order: 10
editUrl: https://github.com/sumanthd032/Glowfin/edit/main/CONTRIBUTING.md
---

<!-- Copied from CONTRIBUTING.md by scripts/gen_docs.py; edit that file instead. -->

Thanks for your interest in improving Glowfin! This guide covers local setup, the commit
convention, and how to get a pull request merged.

By participating you agree to follow the [Code of Conduct](https://github.com/sumanthd032/Glowfin/blob/main/CODE_OF_CONDUCT.md).

## Before you start

- **Bugs and feature ideas:** open an [issue](https://github.com/sumanthd032/Glowfin/issues/new/choose)
  using one of the templates. For anything larger than a small fix, please agree on the approach
  in an issue before writing the code. It saves everyone a rewrite.
- **Looking for something to work on?** The
  [roadmap issue](https://github.com/sumanthd032/Glowfin/issues/35) lists the open work by size,
  and issues labelled
  [`good first issue`](https://github.com/sumanthd032/Glowfin/labels/good%20first%20issue) are
  good entry points.
- **Using AI tools?** They're welcome. Read the [AI policy](https://github.com/sumanthd032/Glowfin/blob/main/AI_POLICY.md): say in your pull
  request which tools you used and what they did, and read and understand every line you submit.
  Pull requests made with AI tools are labelled `ai-assisted` automatically.
- **Security problems** must not be reported in public issues; see [SECURITY.md](/docs/project/security/).

## Development setup

Glowfin is a monorepo: the Python package (`src/glowfin/`), the React web app (`frontend/`) and
the website with the documentation (`website/`). You need [uv](https://docs.astral.sh/uv/), and
Node.js 22.22 or later for the web app and the website.

```bash
# 1. Clone and enter the repo
git clone https://github.com/sumanthd032/Glowfin.git
cd Glowfin

# 2. Install Python dependencies (creates a .venv automatically)
uv sync --extra dev

# 3. Install frontend dependencies
cd frontend && npm install && cd ..

# 4. Copy and fill in local configuration
cp .env.example .env
cp .glowfin.toml.example .glowfin.toml

# 5. Install git hooks
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

## Running the app in development

```bash
./scripts/dev.sh        # runs FastAPI (:8000) and Vite (:5173) together
```

The Vite dev server proxies `/api/*` to the FastAPI server on port 8000.

## Quality gates

Before pushing, make sure these pass (CI runs the same checks):

```bash
uv run ruff check src/         # lint
uv run ruff format --check src/  # formatting
uv run mypy src/               # type checking
uv run pytest                  # tests
cd frontend && npm run lint && npm run typecheck && npm run build
```

`pre-commit run --all-files` runs the backend checks plus prettier and commitlint.

## Documentation

The documentation is part of the website in `website/` (Astro + Starlight), one Markdown file per
page under `website/src/content/docs/docs/`. Preview it while you write:

```bash
cd website && npm ci && npm run dev    # http://localhost:4321/Glowfin/
```

The CLI, configuration, environment and MCP reference tables are generated from the code, and the
changelog, security and contributing pages are copied from the files at the repository root. After
changing any of those, run `uv run python scripts/gen_docs.py`; CI fails when they are stale
(`--check`), when the site doesn't build, when one of its links leads nowhere, and when Glowfin's
own drift check finds documentation the code no longer matches.

## Commit convention

We use [Conventional Commits](https://www.conventionalcommits.org/). Each commit message is:

```
<type>(<scope>): <description>
```

Allowed types: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `style`, `perf`, `ci`,
`build`, `revert`.

Examples:

```
feat(ingestion): add tree-sitter parser with semantic chunking
test(retrieval): add hybrid RRF fusion unit tests
chore(scaffold): initialise monorepo structure and dependencies
```

`commitlint` enforces this on every commit via the `commit-msg` hook.

## Pull request checklist

- [ ] Branch is up to date with `main`.
- [ ] All quality gates pass locally.
- [ ] New behaviour has tests.
- [ ] Commit messages follow the convention.
- [ ] `CHANGELOG.md` updated under `## [Unreleased]` if user-facing.
- [ ] The "AI use" section of the pull request template is filled in.

## Where things live

| Path | What it holds |
|---|---|
| `src/glowfin/ingestion/` | git walker, tree-sitter parser, chunker, doc splitter, embedder |
| `src/glowfin/storage/` | LanceDB tables and full-text index, SQLite metadata, symbol table, indexing pipeline |
| `src/glowfin/retrieval/` | question routing, hybrid search, fusion, rerankers, repo map, glossary |
| `src/glowfin/generation/` | prompt, LLM backends, citation checks, grounding labels |
| `src/glowfin/models/` | the local ONNX models and their download cache |
| `src/glowfin/drift/` | documentation checks: statements, stale names and values, the LLM judge, reports |
| `src/glowfin/explore/` | code tours, diagrams and issue lookup |
| `src/glowfin/mcp/` | the MCP server for coding agents |
| `src/glowfin/api/`, `src/glowfin/cli/` | the FastAPI server and the command line |
| `frontend/` | React + Vite web app |
| `website/` | the website and documentation (Astro + Starlight) |
| `tests/unit`, `tests/integration`, `tests/e2e` | fast tests, pipeline tests, full-server tests |
| `tests/eval/` | the retrieval, answer, drift and issue benchmarks |

[Architecture](https://sumanthd032.github.io/Glowfin/docs/project/architecture/) explains how the
pieces fit together.

## Releasing (maintainers)

1. Move the `## [Unreleased]` notes in `CHANGELOG.md` under a new version heading.
2. Bump `version` in `pyproject.toml` and commit: `chore(release): bump version to X.Y.Z`.
3. Tag and push: `git tag vX.Y.Z && git push origin main vX.Y.Z`.

The `Release` workflow builds the frontend into the wheel, publishes to PyPI via Trusted
Publishing and creates the GitHub release. It refuses to run if the tag and `pyproject.toml`
version disagree.
