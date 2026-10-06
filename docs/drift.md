# Documentation drift

Documentation goes stale quietly: a function is renamed, a flag is removed, a default changes, and
the README keeps saying what used to be true. `glowfin drift` reads your documentation statement
by statement and checks each one against the code at your checkout.

## What it checks

Three checks run in order, each only on what the previous ones left open.

| Check | Finds | Needs |
|---|---|---|
| **Names** | Functions, classes, commands, `--flags`, environment variables and files that the docs mention in code formatting and that the code doesn't have | Nothing: no LLM, no models |
| **Values** | Documented defaults that differ from the literal the code assigns | Nothing: no LLM, no models |
| **Statements** | Concrete statements (numbers, names, quoted strings) that the code contradicts | An LLM |

**Names.** Glowfin looks at text in backticks and at the commands in shell examples. A name is
only reported when there is evidence it was real: it is in the git history (it was renamed or
removed), or something nearly identical exists now, which is offered as "did you mean". A
placeholder in an example (`src/your_module.py`) never existed, so it is left alone. For files,
the suggestion comes from git's own rename record. Environment variables are only checked when
they carry the project's own prefix (`GLOWFIN_` here), so `HOME` or another tool's variable is
never reported.

**Values.** Glowfin pairs names with documented values in three places: tables with a *Default*
or *Value* column, prose such as "`timeout` defaults to 30", and `name = value` lines in TOML and
INI examples. It compares each value with what the code assigns (annotated defaults, pydantic
`Field(default=...)`, keyword defaults, plain assignments). When several places assign the same
name, the one inside a definition named like the documentation's heading wins (`[generation]`
pairs with `GenerationConfig`).

**Statements.** What the first two checks can't settle goes to an LLM, set up for precision:

- the question is "is this statement *incorrect*?", with the verdict first and "unverifiable"
  allowed. Asking whether docs and code are consistent makes models flag nearly everything;
- each statement is shown with the definitions of the names it mentions and the code most related
  to it, and several statements share one call;
- an "incorrect" verdict must cite the lines that show it, and a second, narrower call confirms
  it before it is reported;
- verdicts are cached by statement, evidence and model, so an unchanged run makes no LLM calls
  and a run after edits only re-checks what the edits touched.

Every finding has a status:

| Status | Meaning |
|---|---|
| `stale` | The statement names something that isn't in the code. |
| `contradicted` | The code says otherwise (with the lines that show it). |
| `supported` | The code says the same. |
| `not_found` | Nothing settled it (shown as "Not settled" in the web app). |

`stale` and `contradicted` are the problems: what `--ci` fails on.

## Run it

```bash
glowfin drift .                     # index the repository if needed, then check its docs
glowfin drift . --no-llm            # names and values only: no LLM, no models, no index
glowfin drift --repo my-repo        # check a repository you indexed earlier, by name
glowfin drift . --ci                # exit 1 if any documentation is stale or contradicted
```

`--no-llm` takes seconds and costs nothing, which makes it a good first step and a good CI check.
Without an LLM key, `glowfin drift` runs the same checks and the report says why the rest didn't
run. If the LLM stops partway (a free-tier rate limit, for example), the findings so far are kept,
the verdicts so far are cached, and a second run finishes the rest.

In the web app, open a repository's **Drift Report** page and choose **Run drift check**. Progress
shows while it runs; findings are grouped into *Needs attention*, *Not settled* and *Supported*,
and can be filtered by check and by documentation file.

### Fact-check one statement

```bash
glowfin check "The default timeout is 30 seconds."    # in the repository's folder
```

`glowfin check` runs the same checks on any statement: a sentence from a pull request, an answer
from a chatbot, a line you're about to write. It exits 1 when the statement is stale or
contradicted.

## Reports

```bash
glowfin drift . --format json --out drift.json
glowfin drift . --format github --out drift.sarif --out drift.md
```

| `--format` | Output |
|---|---|
| `markdown` (default) | The problems in full, with the code that disagrees, plus counts. |
| `json` | Every finding, for scripts, baselines and the web app. |
| `sarif` | SARIF 2.1.0 for GitHub code scanning and other tools. |
| `github` | GitHub Actions annotations on each problem's line (the first 50). |

`--out` can be repeated; each file's format comes from its extension (`.md`, `.json`, `.sarif`),
otherwise from `--format`. GitHub annotations always go to standard output, where the runner
reads them. Progress and messages go to standard error, so a JSON or SARIF report on standard
output stays valid.

Each finding in the JSON report has these fields:

| Field | Meaning |
|---|---|
| `claim` | The documentation statement. |
| `doc_file`, `doc_line` | Where it is. |
| `status` | `stale`, `contradicted`, `supported` or `not_found`. |
| `kind` | The check that decided it: `reference` (names), `value` or `claim` (LLM). |
| `reason` | One sentence saying why. |
| `suggestion` | What the code has instead, when known (a name, a path, a value). |
| `subject` | The name or key the check was about. |
| `code_file`, `code_start`, `code_end`, `code_symbol`, `code_excerpt` | The code that settles it. |
| `fingerprint` | The finding's identity across runs; it doesn't change when lines move. |
| `suppressed` | Dismissed by a person (listed, but not counted as a problem). |

## In pull requests

```bash
glowfin drift . --changed-since origin/main
```

`--changed-since <ref>` keeps the findings the change is responsible for: in documentation it
edited, pointing at code it edited, or naming something it removed. Everything is still checked
(cached verdicts cost nothing), so a pull request is held to the drift it introduces rather than
to everything already stale.

`--baseline drift.json` hides every finding already in an earlier JSON report, which is a way to
adopt drift checks on a repository that has known problems.

### GitHub Action

Glowfin ships a GitHub Action. This workflow annotates problems on pull requests, writes the
report to the job summary, keeps one pull-request comment up to date, and fails the check on new
drift:

```yaml
name: Documentation drift

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read
  pull-requests: write # for the comment

jobs:
  drift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # the history is how renamed and removed names are recognised
      - uses: sumanthd032/RepoLens@main
        with:
          comment: "true"
```

By default the action runs only the checks that need no LLM, models or index. To check
statements too, give it an LLM:

```yaml
      - uses: sumanthd032/RepoLens@main
        with:
          llm: "true"
          llm-backend: groq
          llm-api-key: ${{ secrets.GROQ_API_KEY }}
```

With `llm: "true"` the action caches the index, the local models and the verdicts between runs,
so a pull request only pays for the statements its changes touch.

| Input | Default | Purpose |
|---|---|---|
| `path` | `.` | Repository directory to check. |
| `llm` | `false` | Also check statements with an LLM. |
| `llm-backend`, `llm-model`, `llm-base-url`, `llm-api-key` | | The LLM to use (see [Configuration](configuration.md)). |
| `changed-since` | `auto` | Report only drift the change caused. `auto` uses the pull request's base commit, and checks everything on other events. |
| `baseline` | | A JSON report whose findings are already known. |
| `annotations` | `true` | Annotate each problem on its line. |
| `sarif` | `false` | Upload to code scanning (needs `security-events: write`). |
| `comment` | `false` | Keep one pull-request comment with the report (needs `pull-requests: write`). |
| `fail-on-drift` | `true` | Fail when stale or contradicted documentation is found. |
| `version` | | Glowfin version to install; empty uses the action's own version. |
| `python-version` | `3.12` | Python to run Glowfin with. |

The action's outputs are `problems` (the count) and the paths of the `markdown`, `json` and
`sarif` reports.

## Suppressing findings

Some statements are meant to differ from the code (a historical note, an example of what not to
do). Three ways to keep them out of reports:

- **In the documentation.** `<!-- glowfin-ignore -->` at the end of a line skips that line, or on
  a line of its own skips the next one. `<!-- glowfin-ignore-start -->` and
  `<!-- glowfin-ignore-end -->` skip everything between them, and `<!-- glowfin-ignore-file -->`
  skips the file.
- **With a baseline** (`--baseline`), as above.
- **In the web app.** **Dismiss** moves a finding to the *Dismissed* tab. It stays dismissed in
  later runs, because findings are matched by fingerprint rather than by line, and **Restore**
  brings it back.

## What it costs

Only the statements check uses the LLM. On Glowfin's own documentation (402 statements) with
Gemini 3.5 Flash-Lite:

| Run | LLM tokens |
|---|---|
| `--no-llm` | 0 |
| First full run | about 43,000 (15 calls) |
| After editing a few files | 3,600 to 10,400 |
| Unchanged | 0 |

`[drift] max_llm_statements` (default 60) caps how many statements one run sends to the LLM.
Statements with numbers go first, since values and limits are what goes stale most often.
`glowfin usage` shows the tokens spent per day and model.

## How well it works

Glowfin's benchmark plants nine documentation errors in copies of its own repository (changed
defaults, renamed environment variables, functions and commands, a deleted script, a changed port)
and checks that a clean copy produces no false alarms. With Gemini 3.5 Flash-Lite it finds eight
of the nine with no false alarms, and also flags the two lines of that copy's docs that were
already wrong (checked by hand). The drift checker before 0.2 found one of the nine. The
benchmark is `tests/eval/drift_eval.py`.
