---
title: Speed and token use
description: Know what Glowfin costs in disk, time and LLM tokens, and which settings trade speed or tokens for answer quality.
sidebar:
  order: 7
---

Glowfin does most of its work on your machine and calls the language model as little as it
can. This page gives the measured costs (install size, start-up, indexing, time and tokens per
question) and the settings that trade them against quality. Each figure says what it was
measured on; your numbers depend on your CPU, the repository and the LLM provider.

## Install and start-up

The local models run on ONNX Runtime, with no PyTorch:

- **Install size.** A fresh install is about 650 MB (it was 5.3 GB when PyTorch was a
  dependency).
- **Models.** The four default models (embedder, two rerankers, the answer checker) are about
  1 GB, downloaded once with `glowfin models pull` or on first use. `glowfin models list` shows
  each one's size on disk. After that, Glowfin runs offline apart from calls to the LLM
  provider.
- **Start-up.** `glowfin --help` answers in about 0.25 s, and a question reaches the LLM about
  3 s after a cold start (it was about 25 s): the models load in the background, and the LLM
  libraries load only when used.
- **A running server.** When `glowfin serve` (same version, same data folder) is running,
  `glowfin ask` answers through it instead of loading the models itself: about 4 s instead of
  9 s for a cached answer. `--local` turns this off.
- **Coding agents.** `glowfin mcp` starts in a fraction of a second and loads the models on the
  first tool call that needs them.

## Indexing

Indexing has a fast phase and a slow one (see
[Indexing](/docs/concepts/indexing/#searchable-first-embedded-second)):

- **Searchable in seconds.** Scanning, parsing and chunking a repository of 12,000 chunks takes
  about 25 s. From then on you can ask questions, answered from words, names and exact text.
- **Embedding takes minutes.** Search by meaning fills in while the chunks are embedded on the
  CPU. Prometheus (13,600 chunks) indexes in about five minutes on 16 cores; machines with fewer
  cores, such as GitHub's standard 4-core runners, take longer.
- **The default embedder is the fast one.** On the same 1,217 chunks (from cobra, Glowfin, ky and
  requests), `jina-embeddings-v2-small-en` took 62 s and the code-trained
  `jina-embeddings-v2-base-code` 192 s.
- **Tests aren't embedded by default.** They are often half of a project's chunks, so embedding
  them (`embed_tests = true`) roughly doubles the embedding time. They stay searchable by words
  and names either way.
- **Re-indexing is incremental.** Only changed files are parsed and embedded, and embeddings are
  cached by content, so re-indexing Glowfin's own repository after a one-file change takes about
  2 s.

## Time per question

Retrieval and checking run locally; the language model takes most of the time.

- **Search** across the four channels is quick: the exact-text scan, for example, takes about
  30 ms over 14,000 chunks.
- **Reranking** is the largest local cost. The fast reranker takes about 50 ms per candidate;
  the precise reranker about 0.23 s per candidate on its 1,000 characters, for the best 10 plus
  up to three neighbouring parts. Together the precise pass adds about 2 s per question.
- **Graph neighbours**, when turned on, add about 0.4 s.
- **Checking** needs the answer-checking model, which is loaded while the LLM is still writing,
  so loading it doesn't delay the end of the answer.

The answer streams: the first sentence appears as soon as it passes its checks, before the rest
is written. How fast the LLM writes depends on your provider and model.

## Tokens per question

Only the answer itself uses the LLM. Search, reranking, citation checks and the grounding score
are local and cost no tokens.

- **The code sent is capped.** Each question sends at most `max_context_tokens` (3,000) of code,
  estimated at four characters per token, so it fits the rate limits of free LLM tiers. Real
  counts run higher for code. The GitHub bot guide puts one question at one or two LLM calls,
  about 4,500 tokens.
- **The instructions are cached by the provider.** They are identical for every question, so
  providers with prompt caching (Groq on gpt-oss models, OpenAI) serve them from their cache. The
  CLI shows how many prompt tokens came from that cache, and they don't count against
  `daily_token_budget`.
- **Repeat questions are free.** The same question about the same code with the same model is
  answered from a local cache, with no LLM call.
- **Extra calls happen in two cases.** The model reports that the excerpts don't hold the
  answer and a second search finds new code, or no sentence of an answer passes its checks (at
  most `max_retries` more calls). Single bad sentences are dropped instead of
  regenerating the answer: before that change, one model regenerated whole answers for up to
  8,300 tokens and 160 s on a single question (Gemini 3.6 Flash).
- **Reasoning models think in tokens.** With models that reason (gpt-oss, the o-series),
  reasoning tokens count against rate limits and against `max_answer_tokens` (2,048).
  `reasoning_effort = "low"` spends fewer.
- **Deep search** reads twice as much code and costs about twice the tokens.

Other features:

- A code tour is one LLM call (about 4,000 tokens); the same tour again is free.
- Diagrams, `glowfin issue`, the bot's `/glowfin where`, and the `search_code` and
  `find_symbol` tools for coding agents use no LLM. Neither does `glowfin eval`.
- Drift checks on names, files, commands and documented values use no LLM. The LLM check runs
  at low reasoning effort and keeps its verdicts: on Flask, Gson, ripgrep and Prometheus, with
  Gemini 3.5 Flash-Lite and the default 60 statements per run, each project took about 45,000
  tokens and 100 s, and an unchanged rerun takes none.

`glowfin usage` shows today's tokens per model. `daily_token_budget` stops new questions once a
day's budget is spent, and `fallback_model` (set on Groq by default) switches to another model
when the main one's daily quota is used up. See [Stay within free-tier limits](/docs/guides/free-tier/).

## Trading speed and tokens for quality

The defaults favour answer quality at a cost that fits free tiers. These settings move the
balance; the [configuration reference](/docs/reference/configuration/) has each one's details.

| Setting | Default | Faster or cheaper | What it costs |
|---|---|---|---|
| `[index] embedding_model` | `jinaai/jina-embeddings-v2-small-en` | (the default is the fast one) | `jinaai/jina-embeddings-v2-base-code` finds the right code slightly more often (159 vs 156 of 184 benchmark questions) but indexes about 3x slower. |
| `[index] embed_tests` | `false` | keep `false` | `true` makes tests searchable by meaning, at about twice the embedding time. |
| `[index] include_docs` | `true` | `false` indexes less | Questions about setup, configuration and contributing lose their answers. |
| `[retrieval] precise_reranker` | `Alibaba-NLP/gte-reranker-modernbert-base` | `""` saves about 2 s per question | The answering code reaches the top 3 for 71% of benchmark questions instead of 87%. |
| `[retrieval] precise_rerank_top` | `10` | fewer candidates | The precise pass sees fewer candidates. |
| `[retrieval] graph_expansion_hops` | `0` | keep `0` | `1` adds about 0.4 s; it found no extra answers on the retrieval benchmark. |
| `[retrieval] max_context_tokens` | `3000` | `2000` is about a quarter cheaper | On the answer benchmark, 3 more of 18 answers missed the code that answers the question. |
| `--deep` | off | keep off | On: about twice the tokens, for answers that need more code. |
| `[generation] reasoning_effort` | provider default | `"low"` | Less reasoning on hard questions. |
| `[generation] max_retries` | `2` | lower | A failing answer gets fewer chances to produce a checked sentence. |
| `[drift] max_llm_statements` | `60` | lower | Each run checks fewer statements; later runs continue where it stopped. |

The retrieval benchmark (`scripts/eval.sh`) scores search without an LLM; the answer benchmark
asks an LLM 18 real questions.

## Related pages

- [Indexing](/docs/concepts/indexing/) and [Retrieval](/docs/concepts/retrieval/) explain
  what the settings above change.
- [Large repositories](/docs/guides/large-repos/) helps you index big projects faster.
- [Stay within free-tier limits](/docs/guides/free-tier/) covers token budgets, the answer cache and the
  fallback model.
- [Configuration](/docs/reference/configuration/) lists every setting with its default.
- [Local models](/docs/reference/models/) lists the models and their alternatives.
