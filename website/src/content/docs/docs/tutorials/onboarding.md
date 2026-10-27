---
title: Onboard onto a new project
description: Spend your first hour in an unfamiliar repository indexing it, getting oriented, touring a feature, asking checked questions, locating an issue and checking the docs.
sidebar:
  order: 1
---

In this tutorial you spend a first hour on a repository you have never read, the way a new
contributor would. You index it, get a picture of how it is organised, follow one feature through
the code, ask questions and read how each answer was checked, find where an issue lives, and test
a sentence of the docs against the code.

The running example is [Flask](https://github.com/pallets/flask), the Python web framework. Every
step works the same on any repository in a [supported language](/docs/reference/languages/). The
function names and files used below are in Flask's code at the time of writing. What Glowfin
answers depends on the commit you index, so this page doesn't show the answers: it shows how to
read them.

## Before you start

You need:

- Glowfin installed, with a language model set up (see
  [Installation](/docs/getting-started/installation/)). The default provider, Groq, has a free
  tier: create a key at [console.groq.com/keys](https://console.groq.com/keys) and save it with
  `glowfin config set-key groq`.
- Git, to clone the repository.
- About 1 GB of disk for the local search and checking models, which the first command that needs
  them downloads, plus room for the index.

Check the setup:

```sh
glowfin doctor
```

It checks your settings, the API key, the local models, free disk space and your indexes. Each
problem comes with the command that fixes it.

## 1. Index the repository

Clone the repository and index it:

```sh
git clone https://github.com/pallets/flask
cd flask
glowfin index
```

Clone it yourself when you plan to contribute: you will want a checkout to edit, to run the tests
in and to open in your editor. A plain `git clone` (without `--depth`) also has the full history,
which the documentation checks in [step 6](#6-check-what-the-docs-say) use to recognise removed
and renamed names.

Glowfin reads the code, docs and configuration files that Git doesn't ignore, splits them by their
syntax into functions, classes and sections, and builds the search indexes under `~/.glowfin`. You
can ask questions (from another terminal) as soon as the text is indexed, while `glowfin index`
goes on preparing search by meaning. `glowfin status` shows how far it has got, along with the
number of files, the languages found and the indexed commit.

If you only want to read the code, give Glowfin the URL instead. It clones the repository into its
own data folder:

```sh
glowfin index https://github.com/pallets/flask
```

Then run the commands on this page from any folder, and add `--repo flask` to the ones that work
on a repository. Two of them take the repository as an argument instead: `glowfin chat flask` and
`glowfin status flask`. Indexing the URL again pulls the latest commits first.

## 2. Get oriented

Start with the whole repository before you look at any one part of it.

### Read a guide to the repository

```sh
glowfin guide --out ../flask-guide.md
```

`glowfin guide` asks five questions about the repository and writes the answers as one Markdown
file, a section each: what the project does and how the code is organised, the main entry point,
how to install, run and test it, how configuration is read, and the key modules. Writing the file
outside the checkout keeps it out of `git status`. Without `--out`, the guide is printed.

Each section is an answer like any other: every sentence cites the lines it comes from, sentences
whose citations don't hold up are left out, and a section the code doesn't answer says "Not found
in this codebase." The guide costs one LLM call per section. Read it with the code open: the
cited lines are good places to start reading.

### Map the modules

```sh
glowfin diagram
glowfin diagram --path src/flask --limit 30
```

Without a name, `glowfin diagram` draws a module map: the 18 files the rest of the code depends on
most (tests left out) and how they use each other. In the terminal, each file is listed with the
files it uses. `--path` keeps only the files under a folder, and `--limit` shows more of them (up
to 60). Diagrams are drawn from the index, with no language model and no tokens.

### Follow a call flow

Pick a definition from the map and see what calls it and what it calls:

```sh
glowfin diagram Flask.full_dispatch_request
```

The terminal shows the definition, a **Called by** list one level up, and a **Calls** tree two
levels down (`--depth` follows 1 to 4 levels). Name a method as `Parent.name`, or point at a line
as `FILE:LINE`. When a name is defined in several places, Glowfin lists them and asks you to name
one. A call to a name defined in many places, such as `get`, is left out rather than guessed, and
the notes under the diagram say what was left out.

To keep a diagram, `--out flow.md` saves it as Mermaid in Markdown, which GitHub renders.
[Tour a feature and draw its diagrams](/docs/guides/tours-and-diagrams/) has every option.

## 3. Take a tour of one feature

Choose a feature you will need to understand and name it in plain words:

```sh
glowfin tour "how a request is dispatched to a view function"
```

Glowfin searches for the code behind the feature, keeps up to six definitions (code only, not
docs, configuration or tests) and orders them for reading: callers before the code they call, one
thread at a time. One LLM call writes an overview and a short note for each stop. Every note
sentence cites the lines it describes and is checked against them, and a line after the stops says
how many note sentences were verified.

Each stop shows its file and line range. In terminals that support links, the location opens in
your editor. Read the stops in order, with the code beside the notes.

```sh
glowfin tour "how a request is dispatched to a view function" --no-llm         # the reading path only, no tokens
glowfin tour "how a request is dispatched to a view function" --out ../dispatch-tour.md
```

To step through the tour in VS Code with the [CodeTour](https://aka.ms/codetour) extension, save
it as `.tours/dispatch.tour` instead.

When one stop needs a closer look, pass its location to `glowfin explain`:

```sh
glowfin explain src/flask/app.py:1023
```

Use a `FILE:LINE` the tour printed: line numbers differ between commits. `glowfin explain`
answers what the function, method or class at that line does, how it works and where it is used,
with the same citations and checks as any answer.

## 4. Ask questions

### One question at a time

```sh
glowfin ask "how does url_for build the URL for an endpoint in a blueprint?"
glowfin ask 'what does `Flask.make_response` do when a view returns a tuple?'
```

Use the names the code uses where you know them: a function, a file, a setting or an error
message is searched for exactly, and a name in backticks is looked up directly. In a shell, put a
question that has backticks in single quotes, as in the second command, so the shell doesn't run
them.

Here is how to read what comes back:

- **The citations.** Each sentence ends with a file and line range. Before the sentence was shown,
  Glowfin re-read those lines from disk and checked that they exist, that they were among the
  code it searched out for this question, and that the sentence names no code the model wasn't
  shown. A sentence that fails is left out rather than shown with a wrong citation. In terminals
  that support links, a citation opens the cited line in your editor.
- **The verification line.** After the answer, a local model reads each sentence against the
  lines it cites. You see "Every sentence verified" or how many of the sentences were verified,
  with the grounding level (high, medium, low or none). Each sentence that wasn't verified is
  listed as `weak` (partly supported: read the cited lines before relying on it) or
  `not supported` (treat it as unconfirmed).
- **Cited code.** Each cited range, with the function or class it is in.
- **The token line.** What the answer cost, or "From the cache: no tokens used." when the same
  question about the same code was answered before.
- **A "Not shown:" note.** When the code answers only part of the question, a closing note says
  which part the code Glowfin read doesn't show. It makes no claim about the code, so it has no
  citation.

If you get "Not found in this codebase.", Glowfin didn't find code that answers the question and
says so instead of letting the model answer from memory. Try the names the code uses, or search
wider with `--deep`, which reads twice as much code for about twice the tokens.
[Reading an answer](/docs/getting-started/first-question/) explains each part in more detail.

### A conversation

Follow-up questions need a conversation:

```sh
glowfin chat
```

Each new question is sent with the last two questions and the start of their answers, so a
follow-up can say "those" or "it":

```text
› how is an exception raised in a view turned into an error response?
› where are those handlers registered?
```

Inside the chat, `/deep` turns Deep search on and off, `/new` starts a new conversation, `/help`
lists the commands, and `/exit` or Ctrl-D leaves. Conversations are saved:
`glowfin chat --continue` picks up the last one, and the web app shows them too.

## 5. Find where to start on an issue

Pick an open issue from [Flask's issue tracker](https://github.com/pallets/flask/issues) and give
Glowfin its link, with `NNNN` replaced by the issue's number:

```sh
glowfin issue https://github.com/pallets/flask/issues/NNNN
```

Glowfin reads the issue's title, its text and its first 10 comments, and looks for stack traces,
names written as code, files it mentions and its words. It uses no LLM, so it costs no tokens. It
reads the issue with the [GitHub CLI](https://cli.github.com) when that is installed, otherwise
through GitHub's API (with `GITHUB_TOKEN` or `GH_TOKEN` when one is set). Public issues work
without either, within GitHub's limit for anonymous requests.

The result has up to four parts:

- **Start with**: the single best place to begin, with its file and line.
- **Reading path**: up to six places in call order, callers before what they call, each with the
  reason it was chosen (a stack trace frame, a name the issue mentions, a file it names, or its
  words).
- **Tests**: the tests that call those places, and test files named after their files.
- **Named in the issue but not in this checkout**: files and stack trace lines the issue mentions
  that your checkout doesn't have. That can mean the issue was written against another version.

Treat the reading path as a starting point. Draw the call flow of the place it says to start with
(`glowfin diagram`), ask about it (`glowfin ask`, or `glowfin explain` with its `FILE:LINE`), and
run the tests it lists before and after your change.

For a bug report that isn't on GitHub, pass its text instead: `glowfin issue "..."`, or
`glowfin issue - < report.txt`. `--out where.md` saves the result as Markdown with links to the
lines. [Find the code an issue is about](/docs/guides/issues/) covers the rest.

## 6. Check what the docs say

Documentation falls behind the code. Before you rely on a sentence from the docs, or repeat it in
a pull request, check it. Flask's configuration docs give a default for
`PERMANENT_SESSION_LIFETIME`, for example:

```sh
glowfin check "PERMANENT_SESSION_LIFETIME defaults to 31 days."
```

`glowfin check` runs the checks that need no LLM first and asks the LLM only when they can't
settle the statement. It prints one of four verdicts: "Supported by the code", "Contradicted by
the code", "Names something that doesn't exist in the code" or "The code doesn't settle it",
followed by the reason and the code it was judged on. It exits with 1 when the statement is
contradicted or names something that doesn't exist. It works on any sentence: a line from a pull
request, or an answer from a chatbot.

To check all of the documentation at once:

```sh
glowfin drift --no-llm
```

This takes seconds and costs nothing. It finds names, commands, flags, environment variables and
files that the docs mention and the code removed, and documented defaults that the code sets
differently. Each finding carries its evidence, such as the commit that removed a name, and a
confidence level.

Without `--no-llm`, `glowfin drift` also asks the LLM about concrete statements the other checks
can't settle: up to 60 a run by default. It remembers each verdict, so a later run moves on to
statements it hasn't checked yet.

If a finding is real, fixing the docs is a change you can contribute. `glowfin drift --no-llm --fix`
writes the fixes that are certain (a renamed name, a moved file, a changed default) for you to
review with `git diff`. [Work with drift reports](/docs/guides/drift-reports/) explains the
report and its options.

## What the hour cost

Only the language model costs tokens. Everything else ran on your machine.

| Step | Language model |
|---|---|
| `glowfin index`, `glowfin diagram`, `glowfin issue`, `glowfin drift --no-llm` | None |
| `glowfin guide` | One call per section, five sections |
| `glowfin tour` | One call, about 4,000 tokens; the same tour of the same code again costs nothing |
| `glowfin ask`, `glowfin explain`, each question in `glowfin chat` | Usually one call; the same question about the same code again costs nothing |
| `glowfin check` | None when the checks that need no LLM settle the statement |
| `glowfin drift` | Up to 60 statements a run |

`glowfin usage` shows the tokens you have used today, per model.
[Stay within free-tier limits](/docs/guides/free-tier/) shows how to set a daily budget.

## The same in the web app

Most of these steps also work in the web app:

```sh
glowfin serve
```

Open `http://localhost:8000` and choose the repository. Under **Starting points from this code**,
**Get oriented** asks what the project does, how it is organised and where to start reading, and
the other entries are questions drawn from the repository. **Tours** (`g` then `t`), **Map** (`g`
then `m`) and **Doc drift** (`g` then `d`) do what `glowfin tour`, `glowfin diagram` and
`glowfin drift` do, and **Check a statement** does what `glowfin check` does. Every answer appears
as a brief, with each claim beside the code it cites, and the questions you asked with
`glowfin ask` and `glowfin chat` are there too. See [Use the web app](/docs/guides/web-app/).

## Next steps

- [Reading an answer](/docs/getting-started/first-question/): citations, labels, "Not shown"
  notes and how to ask questions that get good answers.
- [Use Glowfin from coding agents](/docs/tutorials/coding-agents/): give Claude Code, Cursor or
  VS Code the same search and checked answers while you make your change.
- [Find the code an issue is about](/docs/guides/issues/): every way to give it an issue, and how
  it chooses places.
- [Index a large repository or monorepo](/docs/guides/large-repos/): what to index on a big
  codebase, and how to ask broad questions.
- [Citations and verification](/docs/concepts/answers/): every check behind an answer and what
  the grounding score measures.
