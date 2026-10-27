---
title: Tour a feature and draw its diagrams
description: Get a reading path through the code behind a feature, and draw call flows and module maps from the index.
sidebar:
  order: 6
---

A tour answers "where do I start reading, and in what order?" for one feature. A diagram shows
what calls a function and what it calls, or how the main files depend on each other. Both work
on a repository you have already indexed (see the [Quickstart](/docs/getting-started/quickstart/)),
from the command line or the web app.

## Take a tour of a feature

Name the feature or flow in plain words, from inside the repository:

```sh
glowfin tour "how a request is authenticated"
```

Glowfin searches for the code the way a question does, with a wide search. It keeps code only
(not docs, configuration or tests), one definition per stop, up to six stops. It
orders them for reading: callers before the code they call, one thread at a time.

One LLM call then writes an overview sentence and a short note for each stop. Every note sentence cites the lines it
describes and is checked against them like an answer sentence. Sentences the code doesn't
support are left out, and the command ends with how many note sentences were verified.

```sh
glowfin tour "how a request is authenticated" --steps 10   # up to 12 stops
glowfin tour "how a request is authenticated" --no-llm     # the reading path only, no tokens
glowfin tour "how a request is authenticated" --fresh      # write the notes again
glowfin tour "how a request is authenticated" --json       # the tour as JSON, for scripts
```

Without notes (with `--no-llm`, without an LLM set up, or once today's token budget is spent),
the tour is still the ordered reading path, and each stop shows the first line of its docstring
when it has one.

Use `--repo` to tour a repository other than the one the current folder is in. All options are
in the [CLI reference](/docs/reference/cli/#glowfin-tour).

## Save a tour

`--out` picks the format from the file extension:

```sh
mkdir -p .tours
glowfin tour "how a request is authenticated" --out .tours/auth.tour   # VS Code CodeTour
glowfin tour "how a request is authenticated" --out auth-tour.md       # Markdown
```

- A `.tour` file is for the [CodeTour](https://aka.ms/codetour) extension for VS Code, which
  finds tours in the repository's `.tours/` folder. Each stop selects the lines of its
  definition, and the file records the commit the tour was written at.
- A `.md` file has the overview, then each stop with its note and the first lines of its code.
  When the checkout has an `origin` remote on a web host (such as GitHub or GitLab), every
  location links to those lines at the indexed commit. It works as an onboarding page or in a
  pull request description.

## What a tour costs

A tour with notes is one LLM call, about 4k tokens, and it counts toward your daily token budget
(see [Tokens and the daily budget](/docs/guides/free-tier/)). The notes are cached on your
machine: the same tour of the same code with the same model costs nothing the second time. When the code
at the stops changes, the notes are written again. `--fresh` skips the cache; `--no-llm` never
calls the LLM.

## Draw a call flow

Name a function, class or method, or point at a line:

```sh
glowfin diagram handle_request            # by name
glowfin diagram Router.handle             # Parent.name for a method
glowfin diagram src/app/router.py:42      # the definition at that line
```

The diagram shows the code that calls the definition (one level up) and the code it calls, two
levels down. `--depth` follows 1 to 4 levels. To stay readable, each box shows at most six
callers or callees, the most-called first and fewer further down, and the whole diagram at most
32 boxes. Notes under the diagram say what was left out, including how many calls come from
tests.

Glowfin links each call to its definition through the calling file's imports first. A call to
a name defined in several places (`get`, `run`) is left out rather than guessed.

When the name you give is defined in several places, Glowfin lists them and asks you to name one
as `FILE:LINE` or `Parent.name`. Qualified names written the way other languages write them work
too: `GlobSet::new`, `Gson#toJson`.

## Draw a module map

Leave the name out to see how the most central files depend on each other:

```sh
glowfin diagram                              # the 18 most central files
glowfin diagram --path src/app               # only files under src/app
glowfin diagram --path src/app --limit 30    # more files (2 to 60)
```

Files are ranked by how much the rest of the code depends on them, tests left out. Arrows stand
for calls and imports between the files, at most the 40 strongest.

## Export a diagram as Mermaid

```sh
glowfin diagram handle_request --mermaid         # print it as Mermaid
glowfin diagram handle_request --out flow.md     # Markdown with a Mermaid block
glowfin diagram --path src/app --out map.mmd     # Mermaid only
glowfin diagram handle_request --json            # nodes, edges and Mermaid as JSON
```

The `.md` file has a title, the repository and commit it was drawn from, the diagram in a
`mermaid` code block (GitHub renders it) and the notes. When the checkout has a web `origin`
remote, every box links to its code at the indexed commit.

Diagrams use no LLM and cost no tokens. They are as current as the index, so run
`glowfin index` after the code changes. A repository indexed by an older version of Glowfin
may have no symbol table; `glowfin diagram` says so and asks you to index it again.

## In the web app

Start the web app with `glowfin serve` and open a repository (see
[Use the web app](/docs/guides/web-app/)):

- **Tours** (press `g` then `t`): type the feature and choose **Start the tour**. Each stop's note
  sits beside its code, with every sentence's check. **CodeTour** and **Markdown** download the
  tour. Topics you toured before stay as buttons to run again, with the notes from the
  cache.
- **Map** (`g` then `m`): choose **Module map** or **Call flow**, then **Choose a definition** for
  a call flow. Drag to pan, use the zoom buttons, and choose a box to open its code. **Copy as
  Mermaid** copies the diagram for a document or pull request.
- Any code you open has a **Call flow** button for the definition it shows.
- The command bar (Ctrl K, or ⌘K on a Mac) can start a tour from whatever you type.

Tours and diagrams are also available over HTTP: see
[Tours and diagrams](/docs/reference/http-api/#tours-and-diagrams) in the API reference.
