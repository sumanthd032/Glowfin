<div align="center">

<img src="https://raw.githubusercontent.com/sumanthd032/Glowfin/main/website/src/assets/glowfin.svg" alt="" width="88">

# Glowfin

**The codebase assistant that shows its work.**

[![CI](https://img.shields.io/github/actions/workflow/status/sumanthd032/Glowfin/ci.yml?branch=main&label=CI)](https://github.com/sumanthd032/Glowfin/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/glowfin)](https://pypi.org/project/glowfin/)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](https://github.com/sumanthd032/Glowfin/blob/main/LICENSE)

[Website](https://sumanthd032.github.io/Glowfin/) ·
[Documentation](https://sumanthd032.github.io/Glowfin/docs/) ·
[Quickstart](https://sumanthd032.github.io/Glowfin/docs/getting-started/quickstart/) ·
[Changelog](https://github.com/sumanthd032/Glowfin/blob/main/CHANGELOG.md) ·
[Contributing](https://github.com/sumanthd032/Glowfin/blob/main/CONTRIBUTING.md)

</div>

Glowfin answers questions about a repository from its checked-out code only. Every sentence of an
answer cites the lines behind it, each citation is re-read from disk before you see it, and each
sentence is labelled by how well those lines support it. When the code doesn't hold the answer,
Glowfin says what is missing instead of filling the gap from the model's memory.

It also finds documentation that no longer matches the code: names, commands, flags and files that
are gone, documented defaults that changed, and statements the code contradicts.

> Glowfin was called **RepoLens** (`pip install repolens-rag`) before 0.2. Existing settings,
> ignore files and indexes keep working, and the `repolens` command still runs for now.

## Install

```bash
pip install glowfin
glowfin config set-key groq    # free key from https://console.groq.com/keys
```

Python 3.11 or later, no GPU. Groq is the default provider; Anthropic, OpenAI, Ollama and any
OpenAI-compatible server (Gemini, OpenRouter, LM Studio, vLLM) work too. See
[Choosing a language model](https://sumanthd032.github.io/Glowfin/docs/getting-started/models/).

## Use it

```bash
cd path/to/a/repository
glowfin index                            # the code, docs and config Git doesn't ignore
glowfin ask "how is a request routed?"   # an answer, with every citation checked
glowfin chat                             # a conversation, with follow-up questions
glowfin serve                            # the web app, at http://localhost:8000
```

| | |
|---|---|
| **Find your way around** | `glowfin tour "authentication"` walks through a feature in reading order; `glowfin diagram handle_request` draws its callers and callees; `glowfin issue <url>` finds the code and tests an issue is about. |
| **Keep docs honest** | `glowfin drift .` lists the docs the code no longer matches. The names and values it checks need no LLM, and a GitHub Action runs it on every pull request. |
| **Coding agents** | `claude mcp add glowfin -- glowfin mcp` gives Claude Code, Cursor, VS Code and other MCP clients the same search, lookups, checked answers and fact-checks. |
| **Fully offline** | With a local model through Ollama, nothing leaves your machine. |

The [Quickstart](https://sumanthd032.github.io/Glowfin/docs/getting-started/quickstart/) takes you
from install to a checked answer, and the
[documentation](https://sumanthd032.github.io/Glowfin/docs/) covers every command, setting and
integration.

## Your code stays on your machine

Indexes, search, reranking and the checks on every answer run locally, and everything is stored
in `~/.glowfin`. Only the language model call leaves your machine: it carries the code excerpts
Glowfin picked for the question, with secrets masked. Glowfin has no telemetry. See
[Privacy](https://sumanthd032.github.io/Glowfin/docs/concepts/privacy/).

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](https://github.com/sumanthd032/Glowfin/blob/main/CONTRIBUTING.md) covers the
development setup, the checks CI runs and the commit convention. Please follow the
[Code of Conduct](https://github.com/sumanthd032/Glowfin/blob/main/CODE_OF_CONDUCT.md), and report security problems privately as
[SECURITY.md](https://github.com/sumanthd032/Glowfin/blob/main/SECURITY.md) describes.

## License

[MIT](https://github.com/sumanthd032/Glowfin/blob/main/LICENSE)
