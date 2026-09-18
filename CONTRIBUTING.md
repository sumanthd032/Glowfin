# Contributing to RepoLens

Thanks for your interest in improving RepoLens! This guide covers local setup, the commit
convention, and how to get a pull request merged.

By participating you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Before you start

- **Bugs and feature ideas:** open an [issue](https://github.com/sumanthd032/RepoLens/issues/new/choose)
  using one of the templates. For anything larger than a small fix, please agree on the approach
  in an issue before writing the code — it saves everyone a rewrite.
- **Looking for something to work on?** Issues labelled
  [`good first issue`](https://github.com/sumanthd032/RepoLens/labels/good%20first%20issue) and
  [`help wanted`](https://github.com/sumanthd032/RepoLens/labels/help%20wanted) are good entry points.
- **Security problems** must not be reported in public issues; see [SECURITY.md](SECURITY.md).

## Development setup

RepoLens is a monorepo with a Python backend (`src/repolens/`) and a React frontend
(`frontend/`). You need [uv](https://docs.astral.sh/uv/) and Node.js 18+.

```bash
# 1. Clone and enter the repo
git clone https://github.com/sumanthd032/RepoLens.git
cd RepoLens

# 2. Install Python dependencies (creates a .venv automatically)
uv sync --extra dev

# 3. Install frontend dependencies
cd frontend && npm install && cd ..

# 4. Copy and fill in local configuration
cp .env.example .env
cp .repolens.toml.example .repolens.toml

# 5. Install git hooks
uv run pre-commit install --hook-type pre-commit --hook-type commit-msg
```

## Running the app in development

```bash
./scripts/dev.sh        # runs FastAPI (:8000) and Vite (:5173) together
```

The Vite dev server proxies `/api/*` to the FastAPI server on port 8000.

## Quality gates

Before pushing, make sure these pass — CI runs the same checks:

```bash
uv run ruff check src/         # lint
uv run ruff format --check src/  # formatting
uv run mypy src/               # type checking
uv run pytest                  # tests
cd frontend && npm run lint && npm run typecheck && npm run build
```

`pre-commit run --all-files` runs the backend checks plus prettier and commitlint.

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

## Where things live

| Path | What it holds |
|---|---|
| `src/repolens/ingestion/` | git walker, tree-sitter parser, chunker, symbol graph, embedder, BM25 |
| `src/repolens/storage/` | LanceDB vectors, SQLite metadata, graph store, indexing pipeline |
| `src/repolens/retrieval/` | hybrid search, RRF fusion, reranker, graph expander |
| `src/repolens/generation/` | prompt, LLM backends, citation validator, grounding scorer |
| `src/repolens/drift/` | doc-claim extraction, NLI checking, drift reports |
| `src/repolens/api/` | FastAPI routes and the ask/drift orchestration |
| `frontend/` | React + Vite web UI |
| `tests/unit`, `tests/integration`, `tests/e2e` | fast tests, pipeline tests, full-server tests |

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how the pieces fit together.

## Releasing (maintainers)

1. Move the `## [Unreleased]` notes in `CHANGELOG.md` under a new version heading.
2. Bump `version` in `pyproject.toml` and commit: `chore(release): bump version to X.Y.Z`.
3. Tag and push: `git tag vX.Y.Z && git push origin main vX.Y.Z`.

The `Release` workflow builds the frontend into the wheel, publishes to PyPI via Trusted
Publishing and creates the GitHub release. It refuses to run if the tag and `pyproject.toml`
version disagree.
