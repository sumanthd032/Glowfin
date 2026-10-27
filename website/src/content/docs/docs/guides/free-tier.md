---
title: Stay within free-tier limits
description: See how many tokens Glowfin uses, cap them per day, and keep answers and drift checks within a free provider's limits.
sidebar:
  order: 10
---

Only the language model costs tokens. Indexing, search, diagrams, `glowfin issue` and the checks
behind every answer run on your machine for free. Free tiers, such as Groq's (the default), limit
the tokens each model may use per day. This page shows how to watch that use and keep it down.

## See what you use

After each answer, the CLI prints what it cost: tokens in (and how many of those the provider
served from its prompt cache), tokens out, and the number of calls. For the day so far:

```sh
glowfin usage
```

It lists each model's calls and tokens, with a **Counted** column: tokens in plus tokens out,
minus cached prompt tokens, which is what providers such as Groq count against their limits. For
Groq's gpt-oss models it also shows how much of the free 200,000 tokens a day you have used. The
day starts at midnight UTC. `--json` prints the same for scripts, and the web app shows it under
**Settings**, **Usage today**.

## What things cost

- **An answer** is usually one LLM call. Its prompt holds Glowfin's instructions, up to
  `max_context_tokens` of code (3,000 by default, estimated at 4 characters a token; code
  usually comes out higher) and the question; the reply is capped at `max_answer_tokens` (2,048,
  reasoning included). A second call happens when the model says the code shown lacks something
  (Glowfin looks for it and asks again), and more when no sentence of an answer could be
  verified (up to `max_retries`, 2 by default). An answer from the
  [GitHub bot](/docs/guides/github-bot/) takes about 4,500 tokens.
- **`--deep`** searches wider and sends twice as much code, for about twice the tokens. Use it
  when an answer misses the code, not by default.
- **A tour** is one call of about 4,000 tokens. `glowfin tour --no-llm` gives the reading path
  with no tokens.
- **A drift check** with the LLM is covered [below](#drift-checks); `glowfin drift --no-llm`
  costs nothing.
- **Free:** search and lookups through the [MCP server](/docs/tutorials/coding-agents/),
  `glowfin diagram`, `glowfin issue` and `glowfin eval`.

## Set a daily budget

```sh
glowfin config set budget 150000
```

`budget` is short for `generation.daily_token_budget`. Before each answer, Glowfin compares
today's counted tokens with it; once they reach it, new answers stop with a message until
midnight UTC. An answer already under way finishes. `0` means no limit.

The budget stops answers wherever they are asked: `glowfin ask`, `chat`, `explain` and `guide`,
the web app, the MCP server and the GitHub bot. Drift checks, tours and `glowfin check` count
towards the day's total but are not stopped by it. It only sees tokens Glowfin recorded in its
own data folder, not other tools that share the API key.

## Let the cache answer repeats

The same question about the same code, with the same model and the same earlier turns of the
conversation, is answered from a local cache with no LLM call. The CLI then says "From the
cache: no tokens used." The answer is still scored against the code. A change to any of those
(the code Glowfin finds, the model, the conversation) asks the model again. In the web app,
**Answer again** skips the cache on purpose.

Tours are cached the same way, and drift verdicts are kept while the code they were judged on
is unchanged.

Separately, Glowfin's instructions are identical for every question, so providers with prompt
caching serve them from their cache. `glowfin usage` shows those tokens as **Cached**, and they
are not part of **Counted**.

## Send less with each call

These settings, all in [Configuration](/docs/reference/configuration/), lower the cost of each
call:

```sh
glowfin config set retrieval.max_context_tokens 2000
glowfin config set generation.reasoning_effort low
```

- `max_context_tokens` (in `[retrieval]`) caps the code sent per question. At 2,000 an answer
  costs about a quarter fewer tokens, but on Glowfin's answer benchmark 3 more of 18 answers then
  missed the code that answers the question.
- `reasoning_effort` (in `[generation]`) applies to models that reason, such as Groq's gpt-oss.
  Reasoning tokens are counted like any others. See
  [Reasoning effort](/docs/getting-started/models/#reasoning-effort).

## Keep going when the daily quota runs out

On Groq, when the default model's daily quota is used up, answers come from
`openai/gpt-oss-20b`, which has its own quota, with a notice. On `openai` and
`openai-compatible`, set `generation.fallback_model` to get the same. See
[Fallback model](/docs/getting-started/models/#fallback-model).

To use another model for one command only:

```sh
GLOWFIN_LLM_MODEL=openai/gpt-oss-20b glowfin ask "where are sessions stored?" --local
```

`--local` makes the command answer itself, with its own settings, even when `glowfin serve` is
running.

## Drift checks

Only the statements check of `glowfin drift` uses the LLM. To keep it cheap:

- `glowfin drift --no-llm` checks names, commands, flags, environment variables, files and
  documented values with no tokens at all.
- Each run asks with low reasoning effort, whatever `reasoning_effort` says.
- `max_llm_statements` (in `[drift]`, 60 by default) caps how many statements one run asks about
  that no earlier run settled. Lower it to spend less per run:

  ```sh
  glowfin config set drift.max_llm_statements 30
  ```

- Every verdict is kept with the code lines it was judged on. A later run reuses it at no cost
  while the statement, its paragraph and those lines are unchanged, and spends its
  `max_llm_statements` on statements not checked yet. Repeated runs work through the whole
  documentation; once every statement has a verdict, a run on unchanged code costs nothing.

On Glowfin's own documentation (402 statements) with Gemini 3.5 Flash-Lite, a first full run
took about 40,000 tokens, a run after editing a few files 3,800 to 16,700, and an unchanged run
none. On Flask, Gson, ripgrep and Prometheus, with the same model, a run of 60 statements took
about 45,000 tokens each. [Drift](/docs/concepts/drift/) explains the checks themselves, and
[Drift reports](/docs/guides/drift-reports/) covers report formats, baselines and per-release
runs.
