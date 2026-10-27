---
title: Introduction
description: What Glowfin is, what it does well, and where to start.
---

Glowfin answers questions about a code repository from the code that is checked out on your
machine. Every sentence of an answer cites the lines it comes from, and each citation is checked
before you see it.

It is for the moment you open an unfamiliar project and need to know how something actually
works there, at this commit, rather than how a chatbot remembers an older version of it.

## What you can do with it

- **Ask how the code works.** `glowfin ask "how are retries configured?"` returns an answer whose
  sentences link to `file:line` ranges, each labelled by how well the cited lines support it.
- **Read answers beside the code.** In the web app (`glowfin serve`), each claim of an answer
  sits next to the lines it cites.
- **Find your way around.** Code tours walk through a feature in reading order; call flow and
  module diagrams are drawn from the code itself.
- **Start on an issue.** `glowfin issue <link>` lists the files and tests an issue is most likely
  about.
- **Keep docs honest.** `glowfin drift` finds documentation that names things the code no longer
  has, states defaults the code sets differently, or says what the code contradicts. It runs in
  CI and comments on pull requests.
- **Give your coding agent checked facts.** The MCP server (`glowfin mcp`) offers search, lookups,
  verified answers and fact-checks to Claude Code, Cursor and other MCP clients.

## What makes it different

- **It doesn't guess.** If the code it finds doesn't answer the question, Glowfin says "not found
  in this codebase" and lists what it looked for. A sentence it can't tie to real lines is not
  shown.
- **It answers about your checkout.** Any branch, tag, commit or fork, including changes you
  haven't committed, because it reads the files on disk.
- **It runs on your machine.** Search, ranking and checking use small local models on your CPU.
  Only the question and a few code excerpts go to the language model you choose, with secrets
  masked, and with Ollama nothing leaves at all. There is no telemetry.
- **It is cheap to run.** Most of the work spends no tokens, so free tiers of hosted models go a
  long way; see [Stay within free-tier limits](/docs/guides/free-tier/).

## Where to start

1. [Install Glowfin](/docs/getting-started/installation/).
2. Follow the [Quickstart](/docs/getting-started/quickstart/): index a repository and ask your
   first question in five minutes.
3. Learn to [read an answer](/docs/getting-started/first-question/): citations, labels and what
   "not found" means.
4. [Choosing a language model](/docs/getting-started/models/), including free and fully local ones.

Then pick what you came for:

- New to a project: [Onboard onto a new project](/docs/tutorials/onboarding/).
- Docs that drift: [Check docs on every pull request](/docs/tutorials/drift-in-ci/).
- Working with an agent: [Use Glowfin from coding agents](/docs/tutorials/coding-agents/).
- Nothing may leave your machine: [Run fully offline](/docs/tutorials/offline/).

## How these docs are organised

- **Getting started** takes you from installation to a first answer.
- **Tutorials** are longer walkthroughs of a whole task.
- **How-to guides** answer one practical question each, such as indexing a large monorepo or
  exposing the server on a network.
- **Concepts** explain how Glowfin works and why: start with
  [How it works](/docs/concepts/how-it-works/), and read [Limitations](/docs/concepts/limitations/)
  before relying on it.
- **Reference** lists every command, setting, endpoint and file, generated from the code.
- **Project** covers contributing, the architecture, the changelog and the security policy.
