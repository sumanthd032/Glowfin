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
glowfin config set-key groq     # asks for the key without showing it
# or: export GROQ_API_KEY=gsk_...
```

To use another backend, switch it and save its key the same way:

```bash
glowfin config set backend anthropic    # or openai, openai-compatible, ollama (fully local)
glowfin config set model claude-sonnet-5-5
glowfin config set-key anthropic
```

`glowfin config show` lists every setting and where it comes from. See
[Configuration](configuration.md).

!!! note "Local models stay local"
    Embeddings, reranking, and the NLI grounding model all run on your machine. The only network
    calls are to the chosen LLM backend (and none at all with Ollama).

## 3. Index a repository

```bash
glowfin index ./path/to/repo
```

This walks the repo (code plus docs and config files), parses it with tree-sitter, builds the
full-text index, symbol table and repo map under `~/.glowfin/`, and embeds the chunks for search
by meaning. On a large repository you can start asking as soon as the text is indexed (seconds);
embedding goes on meanwhile, code first, and `glowfin status` shows how far it has got. Ctrl-C
stops it safely and the next `glowfin index` picks up where it stopped. Run it again after
editing code: only the files that changed are processed (`--full` rebuilds everything). `glowfin index https://github.com/owner/repo` clones a repository first; indexing
the same URL again pulls the latest commits.

Every command finds its repository from the current folder, or from `--repo` (or a positional
argument) given as a name, a folder, a clone URL, `owner/repo`, or the first characters of its
id. Inside a git checkout that isn't indexed yet, Glowfin offers to index it.

```bash
glowfin list                 # every indexed repository, with its status
glowfin status               # the current one: commit, contents, conversations, last docs check
glowfin remove my-repo       # forget its index and conversations (your files stay)
```

The first command that needs the local models downloads them once (`glowfin models pull` does it
up front, `glowfin models list` shows what is cached). After that Glowfin runs without network
access, apart from calls to your LLM provider. Indexing the same path again updates that repo in
place.

## 4. Ask a question

```bash
glowfin ask "how does request routing work?"
```

Sentences appear as soon as each has been checked: every one cites a `file:line-range` span that
is re-read from disk, and sentences that can't be verified are left out. In terminals that
support links, citations open the cited line in your editor (`glowfin config set editor zed`).
How many sentences were verified, the cited code and the tokens the answer cost are printed at
the end. If the code can't answer, Glowfin says so rather than guessing; `--deep` searches wider.

```bash
glowfin chat                            # follow-up questions; /help lists the commands
glowfin chat --continue                 # pick up the latest conversation
glowfin ask "..." --json                # answer, citations and checks as JSON, for scripts
glowfin explain src/app/router.py:42    # the function at that line, explained
glowfin guide --out GUIDE.md            # a verified tour of the repository
glowfin usage                           # tokens used today, per model
glowfin eval                            # is the code your good answers cited still found?
glowfin index . --ref v1.2.0            # index an older version to ask about it
```

Questions from `ask`, `chat` and `explain` are saved as conversations, which the web app shows
too, with buttons to rate each answer. `glowfin eval` searches again for every answer you rated
good and reports whether the code it cited is still found, with no tokens: run it after an
upgrade or a change of settings. While `glowfin serve` is running, `glowfin ask` answers through it, so the local models
don't have to load again (`--local` answers in the command itself).

## 5. Find your way around

```bash
glowfin tour "how a request is authenticated"     # the code behind a feature, stop by stop
glowfin tour "..." --out .tours/auth.tour         # as a VS Code CodeTour (or .md for Markdown)
glowfin tour "..." --no-llm                       # just the reading path, no tokens
glowfin diagram handle_request                    # what calls it and what it calls
glowfin diagram src/app/router.py:42 --mermaid    # the definition at that line, as Mermaid
glowfin diagram --path src/app --out map.md       # how the files under src/app depend on each other
glowfin issue https://github.com/org/repo/issues/123   # the code an issue is about, and its tests
glowfin issue - < bug-report.txt                  # the same from an issue's text
```

A tour searches for the code behind a feature, picks up to six definitions (`--steps` up to 12)
and puts them in reading order, callers before what they call. The LLM then writes a short note
for each stop; every note sentence cites the stop's lines and is checked like an answer, and
sentences the code doesn't support are left out. A tour costs one LLM call (about 4k tokens)
and the same tour again is free.

Diagrams come straight from the index, with no LLM: a call flow shows a definition's callers and
two levels of what it calls, and a module map shows the most central files and their
dependencies. Calls to names defined in several places are left out rather than guessed. Every
box links to its code in the Mermaid output, which GitHub renders in Markdown.

`glowfin issue` maps an issue to the code, with no LLM. It reads the issue's stack traces (the
innermost frame in this repository counts most), the names it puts in code spans, the files it
mentions and its title, and lists where to start, the places to read in order, the tests that
call them, and anything the issue names that this checkout doesn't have. A link is read with
the GitHub CLI when it is installed, else with `GITHUB_TOKEN`; for other trackers, paste the
text. The [GitHub bot](github-bot.md) posts the same on an issue when someone comments
`/glowfin where`.

## 6. Check for documentation drift

```bash
glowfin drift . --no-llm           # stale names and wrong defaults, no LLM needed
glowfin drift .                    # also check statements with the LLM
glowfin drift . --ci               # exit non-zero if docs are stale or contradicted
glowfin check "Retries default to 3."   # fact-check one statement
```

See [Documentation drift](drift.md) for reports, pull requests and the GitHub Action.

## 7. Launch the web UI

```bash
glowfin serve
# open http://localhost:8000
```

The web app shows every answer as a brief: each sentence beside the lines of code it cites,
with its check. Press Ctrl K (⌘K on a Mac) anywhere to ask a question, check a statement, tour
a feature or jump to a definition or file. **Tours** and **Map** do what `glowfin tour` and
`glowfin diagram` do, **Doc drift** shows each finding beside the code it disagrees with, and
any code you open has **Call flow** and **Ask about** buttons. Everything runs from one process
on one port. Press `?` for the keyboard shortcuts.

## 8. Use it from your coding agent

```bash
claude mcp add glowfin -- glowfin mcp
```

Claude Code (and Cursor, VS Code or any other MCP client) can then search the code, look up
definitions with their call sites, read code, ask checked questions, fact-check statements, find
the code an issue is about and read the drift report as tools. See
[Coding agents (MCP)](mcp.md) for the other clients.

## 9. When something doesn't work

```bash
glowfin doctor          # settings, API key, local models, disk, indexes, web app
glowfin doctor --fix    # download missing models, rebuild out-of-date indexes
```

`glowfin doctor` tries the API key against the provider's model list, which costs no tokens
(`--offline` skips that).

## Next steps

- [Coding agents (MCP)](mcp.md)
- [Configuration reference](configuration.md)
- [API reference](api-reference.md)
- [Architecture](ARCHITECTURE.md)
