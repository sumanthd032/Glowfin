# Glowfin

**Ask any repository how it actually works, and get answers grounded in the real code.**

Glowfin is a local-first RAG engine for OSS contributors. It answers questions about any
repository using only the checked-out code: every answer sentence cites a `file:line-range`
span, every citation is re-verified against the file on disk, and a per-answer **grounding
score** tells you how well the answer is supported. A dedicated mode detects where
**documentation has drifted** from the code.

## Three pillars

1. **Grounding enforcement**: verifiable citations, citation validation, and an NLI-based
   grounding score on every answer. No answers from model memory.
2. **Code-native retrieval**: tree-sitter chunking along the syntax tree, chunks embedded locally
   with their file and enclosing definition, dense + BM25 + exact-symbol search fused with RRF,
   cross-encoder reranking, and callers/callees resolved through imports. Docs and config files
   are indexed too.
3. **Doc-drift detection**: reads the docs statement by statement and finds names, commands,
   files and settings that no longer exist and documented values that differ (no LLM needed),
   then has an LLM judge the remaining concrete statements, showing the exact lines that
   disagree. It runs in CI as a GitHub Action.

Around these, Glowfin helps you find your way in a new codebase: follow-up questions in the web
app or `glowfin chat`, focused explanations of one definition (`glowfin explain`), code tours
through a feature with verified notes (exported to VS Code's CodeTour or Markdown), and call-flow
and module diagrams drawn from the index without an LLM.

## Where to next

- [Quickstart](quickstart.md): install, index a repo, ask a question, take a tour, draw a
  diagram, run a drift check.
- [Documentation drift](drift.md): what drift checks find, reports, pull requests and CI.
- [Coding agents (MCP)](mcp.md): use Glowfin from Claude Code, Cursor, VS Code and other
  MCP clients.
- [GitHub bot](github-bot.md): `/glowfin` commands in issues, pull requests and discussions.
- [Configuration](configuration.md): every `.glowfin.toml` option and environment variable.
- [API reference](api-reference.md): REST endpoints and the SSE event stream.
- [Architecture](ARCHITECTURE.md): how ingestion, retrieval, generation and drift fit together.
