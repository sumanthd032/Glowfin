---
title: How it works
description: The path from your repository to a checked answer, in five steps, with links to the details.
sidebar:
  order: 1
---

Glowfin does most of its work on your machine and asks a language model for one thing only:
to write sentences from code it has already chosen. Everything before and after that call is
local, deterministic and cheap.

```text
your checkout ─► index ─► search ─► language model ─► check ─► answer with citations
                 local     local      one call          local
```

## 1. Index the repository

Glowfin reads the files git knows about in your checkout, uncommitted ones included, after your
`.gitignore` and `.glowfinignore` rules. Code is parsed with tree-sitter into definitions
(functions, classes, methods), each with a header saying where it lives. Docs and configuration
are split by heading, table or key. From the same parse it builds a symbol table of definitions,
calls and imports, and a repo map that ranks files by how central they are.

The text goes into a full-text index straight away, so a repository is searchable within
seconds; embeddings for search by meaning are added in the background. Indexing again reads
only the files whose content changed. See [Indexing](/docs/concepts/indexing/).

## 2. Find the code the question is about

For each question, Glowfin decides what kind it is (an overview, setup, a lookup of a name, or a
question about behaviour) and searches four ways at once: by meaning, by keywords, by
definition names and by exact text such as a route or an error message. The results are merged,
and two local reranking models read the question with each candidate to put the code that
answers it first. The best excerpts that fit about 3,000 tokens are kept and numbered.

This step spends no tokens and sends nothing anywhere. See
[Retrieval](/docs/concepts/retrieval/).

## 3. Write the answer from those excerpts

The language model gets the question and the numbered excerpts, with rules: every sentence must
cite the excerpts it comes from, nothing may come from memory, and if the excerpts don't hold the
answer the reply must say so. When the model names definitions it needs but wasn't shown,
Glowfin looks them up in its own index and asks once more.

Usually this is a single call of about 4,500 tokens. Secrets in the excerpts are masked before
they leave your machine. See [Privacy and data flow](/docs/concepts/privacy/).

## 4. Check every sentence

As sentences arrive, Glowfin turns each excerpt citation into a file and line range, narrows it
to the lines that hold what the sentence names, and re-opens the file to confirm those lines
exist. A sentence without a valid citation is not shown. When the answer is complete, a local
model checks how well each sentence follows from its cited lines and labels it verified, weak or
unsupported; the labels add up to the answer's grounding score.

If nothing relevant was found, you get "not found in this codebase" with the names Glowfin
looked for, never an answer from the model's memory. See
[Citations and verification](/docs/concepts/answers/).

## 5. Show it beside the code

The answer reaches you sentence by sentence: in the terminal with clickable `file:line` links,
in the web app with each claim next to the code it cites, or through the MCP server to your
coding agent. Asking the same question about the same code again is answered from a local
cache, without tokens.

## The same engine, other jobs

- **Documentation drift.** Statements in your docs are checked against the code: names, files,
  commands and documented defaults exactly and without a language model; other statements by a
  model that must quote the code that settles them, twice. See
  [Drift detection](/docs/concepts/drift/).
- **Tours and diagrams.** A reading path through a feature, with short verified notes, and call
  flow and module diagrams straight from the symbol table. See
  [Tour a feature and draw its diagrams](/docs/guides/tours-and-diagrams/).
- **Issues.** The files and tests an issue is most likely about, ranked from the names, paths and
  errors it mentions, without a language model. See
  [Find the code an issue is about](/docs/guides/issues/).

How fast each step is and what it costs in tokens is on
[Speed and token use](/docs/concepts/performance/). What none of this can do is on
[Limitations](/docs/concepts/limitations/).
