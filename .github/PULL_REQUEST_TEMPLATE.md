## What does this change?

<!-- A short description of the change and why it's needed. -->

Closes #

## How was it tested?

<!-- Commands you ran, repos you indexed, screenshots for UI changes. -->

## Checklist

- [ ] `uv run ruff check src/ && uv run ruff format --check src/ && uv run mypy src/` pass
- [ ] `uv run pytest` passes, and new behaviour has tests
- [ ] Frontend changes: `npm run lint && npm run typecheck && npm run build` pass in `frontend/`
- [ ] Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/)
- [ ] User-facing change is noted in `CHANGELOG.md` under `## [Unreleased]`
