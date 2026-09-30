#!/usr/bin/env bash
# Retrieval benchmark: indexes pinned repositories (Glowfin itself plus a few well-known
# projects) and scores how well the questions in tests/eval/cases/*.json are answered by
# retrieval. Spends no LLM tokens. Arguments are passed through, e.g.:
#
#   ./scripts/eval.sh --suite glowfin --out before.json
#   ./scripts/eval.sh --compare before.json after.json
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
uv run python -m tests.eval.run_eval "$@"
