---
title: Limitations
description: What Glowfin can't do, where its checks fall short, and what to do instead.
sidebar:
  order: 8
---

Glowfin is built to be right more than to always have an answer. Knowing where it falls short
tells you when to trust it and when to read the code yourself.

## It reads code, it doesn't run it

Glowfin answers from the text of the files: definitions, calls, settings, docs. It doesn't run
the code, its tests or its build, so it can't tell you what happens at run time: how fast
something is, which branch a real request takes, what a variable holds, or what an external
service returns. An answer to "why is this slow?" describes what the code does, and says in its
"Not shown:" note what it can't see.

It also answers about one repository at a time. A question that spans a library and the
application using it needs two questions, one per repository.

## Verified means "the cited lines say this"

Each sentence is checked against the lines it cites, by a local model and by the names it
mentions. A sentence labelled verified is supported by those lines; it is not proof that the
sentence is the whole story or that the code is correct.

- The checking model was trained on English prose, not code. It catches sentences that the
  cited lines don't support, but it can miss a subtle misreading, and it is less reliable for
  answers in other languages.
- A sentence is checked against the lines it cites, not against the rest of the repository. If
  the code that changes the picture was never retrieved, the answer can be accurate about what
  it shows and still incomplete. The "Not shown:" note says what the answer doesn't cover.
- The grounding score summarises the labels. Read it as a warning light: a low score means look
  at the citations; a high score doesn't mean you can skip them for decisions that matter.

[Citations and verification](/docs/concepts/answers/) explains the checks.

## The answer depends on what was found

An answer can only use the excerpts retrieval found, about 3,000 tokens of code by default.

- Questions about behaviour spread over many files ("how does a request flow from the router to
  the database?") get the parts that fit. Ask about one step at a time, or turn on Deep search
  (`--deep`), which searches wider and sends twice as much code.
- When the right code isn't found, Glowfin says so instead of guessing. Naming the function,
  file or setting you mean usually fixes it.
- Tests are searchable by words and names but not by meaning unless `embed_tests` is on, so a
  question phrased in plain words can miss a test that would answer it.

## Only some files are read

- Code in the [supported languages](/docs/reference/languages/) is parsed into definitions.
  Files in other languages are skipped entirely, so questions about them get "not found".
- Code files over 1 MB and docs over 256 KB are skipped, as are binary and minified files.
- What `.gitignore` and `.glowfinignore` hide is never read.

## Edits after indexing

The index is a snapshot of the files when you indexed them. Glowfin doesn't watch for changes:
after you edit, the model still sees the old code, while citations are checked against the files
on disk, so sentences about lines that moved are dropped. Index again after edits; only the
changed files are read, so it takes seconds.

## Call graphs are read, not traced

Callers, callees, the call flow diagram and tours come from the symbol table: names resolved from
the source, with imports, receivers and types taken into account. Calls made through dynamic
dispatch, reflection, dependency injection, callbacks stored in data, macros or generated code
can't be resolved this way, so those links are missing. Where a name is ambiguous, Glowfin
leaves the link out rather than guess, so diagrams err on the side of showing too little.

## Drift checks find some drift, not all

The checks of names, files, commands and documented values are exact: they find what the code
no longer has and the defaults it sets differently. The language-model check looks only at
statements the code can settle, and only reports a contradiction after looking twice, so it
misses more than it invents.

- Statements about behaviour that no single piece of code shows ("requests are retried with
  backoff") are often left unsettled rather than judged.
- Each run checks a limited number of statements with the language model (`max_llm_statements`,
  60 by default); later runs continue where the last one stopped.
- Translations, versioned docs, release notes, blogs and design proposals are not checked, since
  they aren't meant to describe the current code. `[drift] include` and `roles` change that.
- Only Markdown, reStructuredText and AsciiDoc files are read as documentation; docstrings and
  code comments are not checked.

A clean report means no drift was found, not that the docs are correct.
[Drift detection](/docs/concepts/drift/) explains what each check can and can't settle.

## The language model matters

Glowfin keeps a weak model honest (it can't cite what isn't there), but it can't make it
understand code better. Small local models answer "not found" more often and give vaguer
answers than larger hosted ones. Free tiers also have daily limits; see
[Stay within free-tier limits](/docs/guides/free-tier/).

## Finding where an issue lives

`glowfin issue` ranks files by the names, paths and errors an issue mentions. It works best on
issues that quote an error message, a function or a file; an issue that only describes a symptom
in plain words gives it little to go on, and its first suggestion is then a starting point rather
than the answer. See [Find the code an issue is about](/docs/guides/issues/).
