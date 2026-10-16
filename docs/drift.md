# Documentation drift

Documentation goes stale quietly. A function is renamed, a flag is removed, a default changes,
and the README keeps saying what used to be true. `glowfin drift` reads your documentation
statement by statement and checks each one against the code at your checkout.

It is built for precision. A drift report that cries wolf gets switched off, so every finding
carries its evidence (the commit that removed a name, the line that sets a different default) and
a confidence level, and the default report and CI gate only use what the evidence supports.

## What it checks

Four checks run in order; the statements check only takes what the others left open.

| Check | Finds | Needs |
|---|---|---|
| **Names** | Functions, classes, commands, `--flags`, environment variables, Make targets, package scripts and files that the docs mention and that the code removed | Nothing: no LLM, no models, no index |
| **Values** | Documented defaults that differ from what the code sets | Nothing: no LLM, no models, no index |
| **Links** | Links to pages and files a commit moved or deleted, and to headings it renamed or removed | Nothing: no LLM, no models, no index |
| **Statements** | Other concrete statements (numbers, names, quoted strings) that the code contradicts | An LLM and an index |

### Names

Glowfin reads text in code formatting (backtick spans and the lines of shell examples). Prose is
too ambiguous to check without a model. Each mention gets a kind: an identifier, a flag of one of
the project's own programs, a subcommand, an environment variable, a `make` target, an `npm run`
script or a repository path.

A mention is reported only when three things hold:

1. **It is gone.** It isn't a word in any tracked file that isn't documentation. A name kept in a
   Makefile, a CI workflow, a YAML manifest or a struct tag still counts as existing.
2. **It was here.** It was a word in the project's own files at an earlier commit on the
   first-parent history. Glowfin finds the commit that removed it and shows it, with the lines
   where the name was just before.
3. **It was the project's.** Just before the removal, the project *defined* it (a `def`, `func`
   or `class`, a struct field or JSON tag, a flag definition, an environment read, a Make target,
   a `package.json` script). A name the project only *used*, such as a call into another library,
   is reported at low confidence, because the docs may well be about that library.

Names that never existed in the repository (placeholders like `my-cluster`, another tool's flags,
another project's API) have no history, so they are never reported. Neither are mentions in
sentences that talk about the past on purpose ("deprecated", "renamed to", "no longer", "before
v1.2") or under headings like *Migration* or *Deprecated*.

When the removing commit renamed the name, the new spelling is suggested ("use `--resource-ref`
instead"). Glowfin finds it by looking at what replaced the old name on the same lines of that
commit, so the suggestion is what the author actually did, not a guess from similar names. For
files, git's own rename record is used.

Matching respects how names are written:

- `UPPER_SNAKE` names match exactly, so the environment variable `MAX_FORM_PARTS` is not "found"
  in an attribute called `max_form_parts`.
- `CamelCase` names match words with capitals inside them, ignoring case (`serverUrl` is
  `serverURL`), but not a lowercase package of the same letters (`TypeAdapters` is not
  `com.google.gson.typeadapters`). Dependency manifests are the exception: `MarkupSafe` is found
  in `markupsafe>=2.1`.
- Everything else ignores case.
- A flag is stale when its spelling is gone, even if a variable spelled like it remains
  (`--resource-name` removed while `resourceName` stays), unless the code derives the flag from
  that variable (clap or structopt `#[arg(long)]` fields, typer parameters, kong tags).

Some names outlive what defined them. A command's function is renamed while its old name stays in
help texts. The code stops reading an environment variable while the Dockerfile, the compose
file and CI still set it. For the project's own commands and its own prefixed environment
variables, Glowfin also reports a name that is still a word but that nothing defines any more.
The evidence is deliberately lopsided:

- **Then:** an earlier commit must show a definite definition in the project's source. That
  means a command registration (`add_parser("serve")`, `.command("serve")`, `Use: "serve"`,
  `Command::new("serve")`, an `@app.command()` function) or an environment read of the exact
  name (`os.environ.get("NAME")`, `AliasChoices("NAME")`, `$NAME` in a shell script).
- **Now:** nothing in today's code may look even possibly like a definition. That rules out any
  string literal of the command's name, any declaration named after it (`newServeCmd`,
  `ServeOptions`), a file in a `cmd/` or `commands/` folder, and any line with the variable that
  doesn't merely set it (`ENV NAME=`, `NAME: value`, `export NAME=`).
- **Derived:** a variable that a settings library may build from a declared prefix and a field
  that still exists (`env_prefix="APP_"` and `data_dir`) counts as still read.

These findings are `medium` at most, since the word is still there and a person should look.

### Values

Glowfin pairs names with documented defaults in:

- tables with a *Default* column (a *Value* column is not enough: it often holds an example);
- prose that ties a default to a name in code formatting: "`timeout` defaults to 30",
  "`timeout` (default: `30`)", "`timeout` is `30` by default";
- definition lists, where a default belongs to the term being defined, not to other names in the
  line ("- `E2E_REPOSERVER_PORT`: port for `argocd-reposerver` (default: `8081`)");
- settings in TOML, INI and YAML examples whose comment says they are the default;
- a local address next to one of the project's commands ("run `tool serve`, then open
  http://localhost:8000"), which documents that command's `--port` default. It is compared with
  that command's own `--port` (or the project's only one), and skipped when the line gives a port.

It compares each one with what the code sets, reading only definitions that can't be an unrelated
assignment:

| Code | Defaults read |
|---|---|
| Python | class and dataclass fields, pydantic `Field(default=...)`, argparse, click and typer options, `os.getenv("X", "v")`, keyword defaults of public functions, `DEFAULT_X` constants |
| Go | `default:"..."` struct tags, `+kubebuilder:default` markers, `flag`, pflag and cobra flags, kingpin chains (`.Default("...")`), urfave/cli flag structs, environment helpers with a fallback, `DefaultX` constants, and named constants these refer to |
| Rust | clap `default_value`, `impl Default` struct literals |
| JavaScript, TypeScript | commander `.option()` defaults, `process.env.X ?? "v"` |
| Ruby | `ENV["X"] \|\| "v"`, `ENV.fetch("X", "v")` |
| Shell, Make, Docker | `${X:-v}`, `X ?= v`, `ARG` and `ENV` |
| Helm | keys in a chart's `values.yaml`, for docs inside that chart |

Names match across spellings (`max_retries`, `maxRetries`, `--max-retries`), and values across
units (`30s` = `30` = `30.0`, `1m` = `60`). Definitions are narrowed to the docs' own sub-project
(the nearest folder with a `go.mod`, `package.json`, `pyproject.toml` and so on) and, when the
docs' headings name a class, to that class (`[generation]` pairs with `GenerationConfig`).

A value is reported as contradicted only when the code agrees with itself on one other value, the
code's value isn't an "unset" placeholder (`None`, `""`, `0`: the real default is then computed
elsewhere), and a one-word name like `timeout` is pinned down by a heading or a dotted path.

### Links

Links between pages break when a page moves or a heading is reworded. Following every link
through the repository is not enough to tell: a documentation site's routes (`/docs/concepts/`,
`../basics/`), pages generated at build time and build outputs are never in git, so a naive link
check flags hundreds of links that work. In the 16 repositories of the benchmark below, 1,296
of 7,420 relative links lead nowhere in the checkout, and 8 are broken. Glowfin reports a link
only when history vouches for it:

- **a file or folder**: the target existed at an earlier commit and a commit deleted or moved it,
  and no ignore file covers it now (a reference page that is generated now). When git recorded
  the move, the report shows the new place and `--fix` rewrites the link. A folder split into
  several gets no suggestion;
- **a heading** (`api.md#client-options`): the page is there, none of its headings or explicit
  anchors gives that id, and an earlier version of the page had a heading that did. The report
  names the commit that renamed or removed it; when the commit put one heading in its place (or
  one clearly closest to the old wording) that is still there, the new anchor is suggested, in
  the same style as the old one.

Anchors are computed the way GitHub, Docusaurus, Hugo and VitePress do, and the way MkDocs does
(runs of dashes collapsed). Explicit ids count too: `{#id}`, `[](){#id}`, `<a name="...">` and
`id="..."`. Inside a documentation site (a folder with `mkdocs.yml`, `book.toml`, a Hugo,
Jekyll, Docusaurus, VitePress, Astro or Sphinx configuration), only links that name a file are
followed (`../guide/setup.md`, or `index.html` for mdBook's `index.md`): the rest are routes.

Broken files are high confidence. Broken headings are medium: an anchor can also come from
something Glowfin doesn't read (a theme, a shortcode), so a person should look.

### Statements

What the first three checks can't settle goes to an LLM, set up for precision:

- a run asks about the statements this repository's code can settle, best first, without spending
  tokens to choose them: statements naming this repository's functions, classes or modules (not
  another project's, such as a web server's options or a framework's methods), or sitting under a
  heading or list item that does, then statements stating a value or a behaviour (a default, a
  limit, what something returns or raises). Narration ("Here is an example:"), advice ("Use `x`
  instead", "Always include `x`") and history ("New in 2.0", a paragraph opening with
  "Traditionally, ...") count against a statement, and the picks are spread over the
  documentation files, so one long guide doesn't take the whole run. Guides for contributors
  (CONTRIBUTING, coding guidelines, style guides, a `community/` section) set rules for new code
  rather than describe the code there is: they are checked for stale names, not sent to the LLM;
- the question is "is this statement *incorrect*?", with the verdict first and "unverifiable"
  allowed. Asking whether docs and code are consistent makes models flag nearly everything;
- each statement is shown with the definitions of the names it mentions (in the class it names,
  `Gson.fromJson`, and the overload taking the types it gives, `fromJson(Reader, TypeToken)`),
  the code holding the exact text it names (a flag as a flag library declares it, `"color"`;
  a route's last segment, `"/series"`; a path prefix as the start of a string, `"/api/`), the
  code holding most of the values it lists as strings ("one of `path`, `line`, `column` or
  `match`": where the code decides what each means), where
  the code raises what a statement says is raised (`raise Timeout`, `throw new Timeout`), where
  the code fills in a setting a statement about defaults names ("enabled even when the
  configuration has no `waitForPodsReady` section": `cfg.WaitForPodsReady = ...` in the code that
  sets defaults, often far from where the setting is read), and
  the code most related to it, cut to the lines around what it names. Code that uses a name
  comes before code that only mentions it in a message. Only the code the docs describe is
  shown: not tests (unless the documentation is about tests), and not the code in the
  documentation's own folders (a `docs/` or `website/` folder, or any top-level folder holding
  mostly documentation, such as mdBook's `guide/`): plugins that build the site, tables for it,
  example projects. Several statements share one call. Under a heading that names one source
  file ("### scorer.py: Grounding scorer"), the parts of that file closest to the statement
  come first, since a sentence like "returns the score" there means that file's function, a
  nested list item is read with the item above it ("high: >= 0.75" under "Returns the score and
  verdict"), and a sentence that leans on the one before it ("It is set to 1000 by default.") is
  read with that sentence;
- an "incorrect" verdict must cite the lines that show it, in the code rather than its tests (a
  test checks its own example, not the one in the docs). A second, narrower call then reads the
  statement within its whole paragraph, since a later sentence may limit it ("With this feature
  enabled, ... instead"), and has to say what the statement claims, quote the code that settles
  it, say what that code does, whether it runs in the case the statement is about, and whether
  the code shown rules the statement out or merely doesn't show it (a router mounted without a
  prefix may set its own). A quote that isn't in the code shown or is only a comment or docstring
  (documentation too, and just as likely to be out of date), code from another case, a
  contradiction resting only on what the code shown lacks, or two sides that say the same thing
  drop the finding. This call also sees the code calling the cited lines (a caller may fall back
  to a default the cited function doesn't) and where a value the cited lines compute is used
  next (a flag computed there and acted on further down);
- a last call asks the opposite question, "is this statement right?", with all the code found
  for the statement, and is asked to consider defaults, callers, values set elsewhere and loose
  wording. It is asked twice, with the code in both orders, and the finding stands only if both
  answers say the statement is wrong and quote the code that rules it out. Models lean towards
  agreeing with the question they are asked, and a small model's answer can turn on which code
  it reads first; a contradiction that survives all of these questions is far more often real;
- verdicts are asked for at temperature 0, so the same evidence gets the same verdict. A reply
  that isn't valid JSON is read verdict by verdict, and statements it leaves out are asked once
  more;
- each verdict is kept with the code lines it was judged on. A later run reuses it at no cost
  while the statement, its paragraph and those lines are unchanged, and spends its LLM budget on
  statements no run has settled yet, so repeated runs cover all of them, and each report carries
  every verdict known so far. An edit to a statement or to the code it was judged on makes it a
  new question.

A model's reading of prose is never hard evidence, so these findings are at most medium
confidence.

## Which documentation is checked

Most false drift alarms come from text that was never meant to match today's code. Glowfin gives
every documentation file a role from its path (and, for generated files, its first lines) and
checks only the docs that describe the code as it is now:

| Role | Examples | Checked |
|---|---|---|
| Current | `README.md`, `docs/**` | Yes |
| Process | `CONTRIBUTING.md`, `SECURITY.md`, `RELEASING.md` | Yes (medium confidence at most) |
| Versioned | `versioned_docs/version-1.4/`, `docs/v1.2/`, `release-3.1.x/` | No |
| Translation | `docs/de/` beside `docs/en/`, `README.zh-CN.md` beside `README.md` | No |
| Design | `keps/`, `proposals/`, `rfcs/`, `adr/`, `ROADMAP.md` | No |
| History | `CHANGELOG.md`, `docs/migration/`, `UPGRADING.md` | No |
| Blog | `blog/`, `_posts/`, `announcements/` | No |
| Generated | a "DO NOT EDIT" marker, or a `README.md.gotmpl` beside it | No |
| Template | `.github/`, `templates/`, `cookiecutter/` | No |
| Fixture | `tests/`, `testdata/`, `fixtures/` | No |
| Vendored | `vendor/`, `third_party/`, `node_modules/` | No |
| Legal | `LICENSE`, `NOTICE`, `AUTHORS` | No |

Reports say what was left out and why ("Not checked: 129 translations, 12 docs of older
releases"), so nothing is skipped silently.

A repository can correct the classification in its `.glowfin.toml`:

```toml
[drift]
exclude = ["docs/legacy/**"]                       # never check these
include = ["docs/proposals/accepted/**"]           # check these, whatever their path says
roles = { "site/content/en/archive/**" = "versioned" }
```

## Confidence

Every problem has a confidence level, decided by its evidence:

| Level | Web app | Means | Examples |
|---|---|---|---|
| `high` | Certain | Hard evidence | A name the project defined and a commit removed; a file that was deleted or moved; a default the code sets differently, in one place |
| `medium` | Likely | Strong evidence, but a person should look | A flag the docs don't tie to a program; an environment variable without the project's prefix; findings in process docs; LLM verdicts |
| `low` | Possible | Weak evidence | A name the project only used (often another library's) |

Reports list `medium` and above by default and count the rest. CI fails only on `high`, so a
gate never blocks a pull request on a judgment call.

```bash
glowfin drift . --min-confidence low       # list every finding
glowfin drift . --ci --fail-on medium      # also fail on likely drift
```

Both defaults can be set for a repository:

```toml
[drift]
min_confidence = "medium"   # the least certain findings a report lists
fail_on = "high"            # the least certain findings that fail --ci
```

## Run it

```bash
glowfin drift .                     # index the repository if needed, then check its docs
glowfin drift . --no-llm            # names and values only: no LLM, no models, no index
glowfin drift --repo my-repo        # check a repository you indexed earlier, by name
glowfin drift . --ci                # exit 1 on high-confidence stale or contradicted docs
```

`--no-llm` needs under 25 seconds even on repositories with 30,000 documentation statements,
and costs nothing, which makes it a good first step and a good CI check. Without an LLM key,
`glowfin drift` runs the same checks and the report says why the rest didn't run. If the LLM
stops partway (a free-tier rate limit, for example), the findings so far are kept, the verdicts
so far are cached, and a second run finishes the rest.

The history is how removed names are recognised, so check a full clone. In a shallow clone
only the fetched history is searched, and the report says so.

In the web app, open **Doc drift** (or press `g` then `d`) and choose **Check the docs**. The
findings of the checks that need no LLM appear within seconds, while the LLM works through the
remaining statements. Each finding shows its confidence, the commit that removed the name with a
link to it once it is pushed, the lines where the name was before, and the fix. Findings are
grouped into *Needs attention*, *Not settled* and *Supported*, and can be filtered by check and
by documentation file. Less certain findings are counted, and listed on request.

### Fix what's certain

```bash
glowfin drift . --no-llm --fix      # then review the edits with git diff
```

Some drift has exactly one right fix, and Glowfin writes it for you:

- **a renamed name**: the suggestion comes from the commit that renamed it, and the new name
  must still be in the code now. The old name is replaced only where the docs write it as code
  (inside backticks, or on a line of an example block), so prose that happens to share the word
  is left alone;
- **a moved file**: git's rename record gives the new path, which must exist;
- **a changed default**: the documented value is replaced with the code's when it appears once in
  the statement (in a table, once in the *Default* cell) and both have the same form (two numbers,
  two booleans, two durations, two words). A `30s` is never rewritten to a bare `60`.

`--fix` applies the fixes of high-confidence findings; `--fix-confidence medium` adds the likely
ones. Each fix is checked against the file before it is written, so a line edited since the check
ran is left alone. Reports show every fix as a diff, and the web app shows it under the finding
as a **Suggested edit** with the changed words marked and a button to copy the fixed line.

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
| `markdown` (default) | The problems grouped by confidence, each with why, the fix, where the name was before the change and the code, plus counts. |
| `json` | Every finding, for scripts, baselines and the web app. |
| `sarif` | SARIF 2.1.0 for GitHub code scanning: `warning` for high confidence, `note` otherwise. |
| `github` | GitHub Actions annotations on each problem's line (the first 50): `::warning` for high confidence, `::notice` otherwise. |

`--out` can be repeated; each file's format comes from its extension (`.md`, `.json`, `.sarif`),
otherwise from `--format`. GitHub annotations always go to standard output, where the runner
reads them. Progress and messages go to standard error, so a JSON or SARIF report on standard
output stays valid.

The JSON report has `findings`, `counts` (by status and by confidence, plus how many were
hidden), `min_confidence`, `statements` (how many were read), `skipped_docs` (files left out, by
role) and `notes` (limits of the run, such as a shallow clone). Each finding has these fields:

| Field | Meaning |
|---|---|
| `claim` | The documentation statement. |
| `doc_file`, `doc_line` | Where it is. |
| `doc_role` | The role of its file (`current` or `process`). |
| `status` | `stale`, `contradicted`, `supported` or `not_found`. |
| `confidence` | `high`, `medium` or `low`. |
| `kind` | The check that decided it: `reference` (names), `value` or `claim` (LLM). |
| `reason` | One sentence saying why. |
| `suggestion` | What the code has instead, when known (a name, a path, a value). |
| `subject` | The name or key the check was about. |
| `code_file`, `code_start`, `code_end`, `code_symbol`, `code_excerpt` | The code that settles it. |
| `fix` | A certain fix, as edits to the doc's lines: `[{"line", "before", "after"}]`. |
| `evidence` | For names: `commit`, `date`, `subject` (the commit's), `published` (whether the commit is on the remote), `before` (`[file, line, text]` where the name was), `defined`, `read_from_env`. For values: `binding` (what kind of definition) and `sites` (how many). |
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

### Per release

```bash
glowfin drift . --changed-since previous-release
```

`previous-release` stands for the newest tag before `HEAD`: on a release commit, the release
before it; between releases, the last one. The report then holds the drift the release brings,
which is the list to go through before publishing it. It needs the tags (`git fetch --tags`, or
`fetch-depth: 0` in GitHub Actions).

### GitHub Action

Glowfin ships a GitHub Action. This workflow annotates problems on pull requests, writes the
report to the job summary, keeps one pull-request comment up to date, and fails the check on new
high-confidence drift:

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

### For organisations: suggestions, a fix pull request and a tracking issue

On a pull request, `suggestions: "true"` posts each certain fix on a line the pull request
touches as a suggested change, which the author applies with one click. A suggestion is posted
once, not again on every push. Fixes on other lines are in the report the comment carries.

On the default branch, run the action on a schedule to keep every repository's docs honest
without anyone running it:

```yaml
name: Documentation drift sweep

on:
  schedule:
    - cron: "0 6 * * 1" # every Monday
  workflow_dispatch:

permissions:
  contents: write # push the branch with the fixes
  pull-requests: write # open the pull request
  issues: write # keep the tracking issue

jobs:
  drift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: sumanthd032/RepoLens@main
        with:
          fix-pr: "true"
          issue: "true"
          fail-on-drift: "false"
```

- `fix-pr: "true"` applies the certain fixes and keeps one pull request with them, from the
  branch `glowfin/docs-drift`, with each fix and its reason in the description. A later run
  updates the same pull request. GitHub only lets workflows open pull requests when **Allow
  GitHub Actions to create and approve pull requests** is on in the repository's (or the
  organisation's) Actions settings.
- `issue: "true"` keeps one issue titled *Documentation drift* with the latest report: opened
  when the report lists a problem (at `min-confidence` or above), updated on every run, closed
  when none is left. Only full runs touch it: a run limited by `changed-since` sees part of the
  picture, so it leaves the issue alone.

To check each release as well, run the action when a release is published, limited to what
changed since the previous one:

```yaml
on:
  release:
    types: [published]

jobs:
  drift:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0 # the tags
      - uses: sumanthd032/RepoLens@main
        with:
          changed-since: previous-release
          fail-on-drift: "false"
```

Maintainers answer findings in comments. Each finding in the report ends with its ID; a comment
with

```text
/glowfin dismiss 9718b996513b22d3 The old flag is quoted on purpose: it is the migration example.
```

dismisses it from the next run on (several IDs in one line work too), and
`/glowfin restore 9718b996513b22d3` takes that back. On a pull request the comments go on the
pull request; on scheduled runs, on the tracking issue. Only comments by the repository's
owners, members and collaborators count, so nobody else can silence a finding; commands inside
code blocks or quotes are ignored. A dismissal made in a comment lasts as long as that pull
request or issue; to keep it, copy it into `.glowfin.toml` (see
[Suppressing findings](#suppressing-findings)).

To roll this out across an organisation, put the workflow in a repository's
`.github/workflows/` (or in the organisation's `.github` repository as a workflow template), and
set `[drift]` options per repository in its `.glowfin.toml`.

| Input | Default | Purpose |
|---|---|---|
| `path` | `.` | Repository directory to check. |
| `llm` | `false` | Also check statements with an LLM. |
| `llm-backend`, `llm-model`, `llm-base-url`, `llm-api-key` | | The LLM to use (see [Configuration](configuration.md)). |
| `changed-since` | `auto` | Report only drift the change caused. `auto` uses the pull request's base commit, and checks everything on other events; `previous-release` uses the newest tag before the checked-out commit. |
| `baseline` | | A JSON report whose findings are already known. |
| `dismiss-comments` | `true` | Honour `/glowfin dismiss <ID> <reason>` and `/glowfin restore <ID>` comments by maintainers, on the pull request or the tracking issue. |
| `annotations` | `true` | Annotate each problem on its line. |
| `sarif` | `false` | Upload to code scanning (needs `security-events: write`). |
| `comment` | `false` | Keep one pull-request comment with the report (needs `pull-requests: write`). |
| `suggestions` | `false` | On pull requests, post certain fixes as suggested changes (needs `pull-requests: write`). |
| `fix-pr` | `false` | Outside pull requests, keep one pull request with the certain fixes (needs `contents: write` and `pull-requests: write`). |
| `issue` | `false` | Keep one *Documentation drift* issue with the latest report (needs `issues: write`); runs limited by `changed-since` leave it alone. |
| `fail-on-drift` | `true` | Fail when stale or contradicted documentation is found. |
| `fail-on` | `high` | The least certain findings that fail the check: `high`, `medium` or `low`. |
| `min-confidence` | `medium` | The least certain findings the report lists. |
| `version` | | Glowfin version to install; empty uses the action's own version. |
| `python-version` | `3.12` | Python to run Glowfin with. |

The action's outputs are `problems` (the number of findings at `fail-on` confidence or above,
which decides whether the check fails), `listed` (the number the report lists, at
`min-confidence` or above, which decides whether the comment and the issue are opened),
`scoped` (`true` when `changed-since` limited the run) and the paths of the `markdown`, `json`
and `sarif` reports.

## Suppressing findings

Some statements are meant to differ from the code (a historical note, an example of what not to
do). Ways to keep them out of reports:

- **In the documentation.** `<!-- glowfin-ignore -->` at the end of a line skips that line, or on
  a line of its own skips the next one. `<!-- glowfin-ignore-start -->` and
  `<!-- glowfin-ignore-end -->` skip everything between them, and `<!-- glowfin-ignore-file -->`
  skips the file.
- **In `.glowfin.toml`.** `[drift] exclude` leaves whole files or directories out (see
  [Which documentation is checked](#which-documentation-is-checked)).
- **By ID, in `.glowfin.toml`.** Every finding has an ID (its fingerprint, at the end of each
  finding in the Markdown report and as `fingerprint` in JSON). It stays the same when lines
  move, and changes when the statement's text does, so a dismissal never outlives the wording
  it was about. List the ones you have looked at, with the reason, where reviewers see them:

  ```toml
  [drift.dismissed]
  "9718b996513b22d3" = "The old flag is quoted on purpose: it is the migration example."
  ```

- **On the command line.** `--dismiss <ID>` (repeat it for several) dismisses for one run, on
  top of the IDs in `.glowfin.toml`.
- **In comments**, where the GitHub Action runs: `/glowfin dismiss <ID> <reason>` (see
  [For organisations](#for-organisations-suggestions-a-fix-pull-request-and-a-tracking-issue)).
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
| First full run | about 40,000 |
| After editing a few files | 3,800 to 16,700 |
| Unchanged, once every statement has been checked | 0 |

`[drift] max_llm_statements` (default 60) caps how many statements one run asks the LLM about
that no earlier run settled. The statements this repository's code is most likely to settle go
first (see [Statements](#statements)); verdicts kept from earlier runs, and verdicts cached for
the same evidence, don't count. On a large project, each run checks the next 60 until all are
checked, and the report says how many are left; after that, a run only asks about what changed.
`glowfin usage` shows the tokens spent per day and model.

## How well it works

Four benchmarks measure the checks. All of them are in `tests/eval/` except the last, which is
run by hand.

**Real repositories, no changes** (`drift_realworld.py`). The checks that need no LLM run on 16
well-known projects in Go, Python, Rust, Java, Ruby, JavaScript and C: kueue, cluster-api,
argo-cd, prometheus, cobra, fastapi, pydantic, flask, requests, uv, ripgrep, mdBook, vite,
jekyll, gson and curl. Together they have 2,517 documentation files and 159,730 statements. Every
finding was checked by hand (`drift_audit.json`):

| Confidence | Findings | Real drift | Precision |
|---|---|---|---|
| High (fails CI) | 13 | 13 | 1.00 |
| Medium (listed) | 9 | 9 | 1.00 |
| Low (counted, hidden) | 25 | 7 | 0.28 |

So the default report on these 16 projects lists 22 problems, all of them real: functions,
files, flags and settings the docs still name after the code removed them, some for years, and
links to sections and folders that were renamed, removed or split. No repository takes more than
26 seconds.

**Planted changes** (`drift_planted.py`). In a copy of each of the same projects, six names the
docs mention (functions, types, flags, environment variables, files) are renamed in the code and
committed, and a few documented defaults are changed. All 96 renames are reported at medium
confidence or above, on the right lines, with the right new name suggested; 8 of the 9 changed
defaults are reported; and the changes add no other findings. A third kind renames only the
definition of a command or variable while its word stays in help texts, tests, scripts and
Dockerfiles: 6 of 43 are reported. The rest are left alone on purpose, since something in the
code could still define them (a file in a commands folder, a test that sets the variable).

**Planted errors with an LLM** (`drift_eval.py`). Nine errors are planted in copies of Glowfin's
own docs (changed defaults, renamed environment variables, functions and commands, a deleted
script, a changed port), and a clean copy checks for false alarms. With Gemini 3.5 Flash-Lite the
checks together find all nine with no false alarms, and also flag lines of that copy's docs that
were already wrong (checked by hand): one to three of the three, depending on the run. With the
weaker Gemini 3.1 Flash-Lite they find all nine and two of the three, with one false alarm
(two before the last look described in [Statements](#statements) was added): "Mounts all API
routers under `/api/`", where each router sets the prefix itself. That costs about 74,000 tokens
on the first run and none on an unchanged rerun.

**The LLM check on large projects.** On Flask, Gson, ripgrep and Prometheus, with Gemini 3.5
Flash-Lite and the default 60 statements per run, the code settles 91 of the 237 statements
asked about (supported or contradicted; 41 of 160 when statements were picked by "has a number").
Two are reported as contradicted, and both are real: ripgrep's FAQ lists four `--colors` types
while the code has had a fifth, `highlight`, since 2025, and Prometheus' recording rules page
says `promtool check rules` prints the parsed rules, while it prints how many it found. Each
project takes about 45,000 tokens and 100 seconds.

On twelve more projects (cobra, requests, mdBook, jekyll, uv, cluster-api, fastapi, vite,
pydantic, curl, argo-cd and kueue), with the weaker Gemini 3.1 Flash-Lite, an earlier version of
this check reported 11 contradictions among the 660 statements it asked about, and all 11 were
wrong when checked by hand: a caller falling back to a default the cited function doesn't set, a
default filled in by another file, a flag computed in one place and acted on further down, a
coding guideline, a paragraph about how things used to work, code that builds the docs site.
Each led to one of the rules above. Run again on the five projects that had them, it reported 2
contradictions among 299 statements, both wrong too; with the changes they then led to (code
that uses a name ranked above code that only logs it, the last look asked in both orders), one
is found to be correct and the other is dropped, while the ripgrep and Prometheus errors are
still reported. Each of these projects takes 60,000 to 85,000 tokens per run on that model.
