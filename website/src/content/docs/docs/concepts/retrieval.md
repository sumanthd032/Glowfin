---
title: Retrieval
description: Understand how Glowfin finds the code that answers a question, and which settings make it search wider or cheaper.
sidebar:
  order: 3
---

An answer can only be as good as the code it is written from. This page explains how Glowfin
picks the few excerpts the language model reads for each question, why it searches the way it
does, and what to change when the right code is not found. Retrieval runs entirely on your
machine and spends no LLM tokens.

## Question routing

Before searching, Glowfin decides what kind of question it has. This uses rules, not a model
call, so it costs no time and no tokens. The checks run in this order:

- **Overview**: how the project is organised, the project's architecture, its entry points,
  where to start, what it does. A question about one part's architecture ("the plugin manager
  architecture") or about "an entry point loaded command" is a code question. The opening of the README and the first chunks of the most central files
  in the [repo map](/docs/concepts/indexing/#the-symbol-table-and-the-repo-map) join the
  candidates, since no single chunk answers such a question.
- **Setup**: how to install, configure, deploy, contribute, run the tests or lint, which
  environment variables or language versions apply, Docker, CI. Some of these words also name
  parts of the code ("the dependency chain", "the configuration classes", "the hook
  installation"), so on their own they make a setup question only when someone asks how to do
  something ("how do I configure it", "can I install").
- **Lookup**: the question names code, such as `select_context`, `NonError.wrap`, `parse()`, or
  any snake_case or camelCase word. Exact name matches count extra.
- **Code**: everything else.

The kind sets how much each type of chunk counts against code:

| Question | Code | Configuration | Docs |
|---|---|---|---|
| Code, lookup | 1.0 | 0.6 | 0.4 |
| Setup | 0.8 | 1.0 | 1.0 |
| Overview | 1.0 | 0.6 | 1.0 |

Code is preferred for questions about behaviour because documentation can be out of date
(finding where it is out of date is what [drift checks](/docs/concepts/drift/) are for). Tests
count half as much as the code they test unless the question is about tests: they use the same
words as the implementation, but a question about behaviour is answered by the implementation.
"Fixture" on its own doesn't make a question about tests, since in a test framework fixtures
are the product itself.

## Four search channels

Each channel ranks the repository's chunks in its own way, and they run together:

- **Meaning.** The question is embedded with the same local model as the code, and the
  `top_k_dense` (20) nearest chunks are taken. This finds code that does what the question
  describes in other words. While a repository is still being embedded, it ranks the chunks
  embedded so far; before the first vector exists it is skipped.
- **Keywords.** A full-text (BM25) search over identifier-aware words, with file and symbol
  names weighted double, takes the best `top_k_bm25` (20). Words that carry no signal in a
  question about code ("how", "does", "function", "repository") are left out. This finds rare
  words and exact identifiers.
- **Symbol names.** Definitions whose name the question spells out, as written
  (`select_context`, `NonError.wrap`) or as plain words ("statement judge" finds
  `StatementJudge`), looked up in the symbol table. Questions often describe code instead of
  naming it, so a few common forms are tried too: plurals ("option values" finds
  `option_value`), a role word turned into the verb that names the function ("the option value
  formatter" finds `format_option_value`, "node rendering" finds `render_node`), and an owner
  followed by one of its members ("the pytester fixture's getitem method" finds
  `Pytester.getitem`). Phrases count only when they match a few definitions, so ordinary words
  don't pull in every function that shares them.
- **Exact text.** When the question quotes text the code would hold character for character,
  the chunks holding it: text in quotation marks, a URL path such as `/federate`, a long flag
  such as `--max-count` (also looked for as `"max-count"`, the way most flag libraries declare
  it), or backticked text that isn't a plain name (`.rgignore`, `X-Request-Id`). Code is ranked
  before tests and docs, which repeat a route or a message far more often than the code that
  serves it. This is a scan of the stored text, about 30 ms over 14,000 chunks.

The exact-text channel exists for a common case the others miss. A route registered halfway
down a long function is the one line that answers "where is `/federate` handled?", yet neither
its words nor its meaning stand out in that function.

## Project terms

Projects have their own words for their code. An issue says "KCP" or "admission check" where
the code says `KubeadmControlPlane` and `AdmissionCheck`, and neither search by meaning nor
keywords know that. When a question uses a term from the project's glossary, Glowfin searches
it together with the code names the term stands for, and the prompt gets one line saying what
the term means ("In this project, KCP means KubeadmControlPlane.").

The glossary comes from a `[glossary]` table in the repository's own `.glowfin.toml`, from its
glossary pages, and from the code itself. How each source works, and when you need to write one,
is in [Project terms](/docs/guides/glossary/).

## Fusion

The four rankings are merged with weighted Reciprocal Rank Fusion: each channel adds
`weight / (60 + rank)` to every chunk it found. A chunk ranked highly by any channel surfaces,
and chunks found by several channels rise further, without the channels' scores needing a
common scale. The weights are 1.0 for meaning and keywords, 1.2 for symbol names (1.5 for lookup
questions) and 1.5 for exact text. Each fused score is then multiplied by the chunk's weight for
the question kind (the table above), and the best 20 go on.

Optionally, with `graph_expansion_hops = 1`, the callers and callees of the top five candidates
(resolved through the symbol table) join the candidates before reranking. A neighbour then
reaches the prompt only if the reranker also finds it relevant. This is off by default: on the
retrieval benchmark it found no extra answers and added about 0.4 s per question.

Glowfin can also embed an LLM-drafted code snippet with the question (HyDE), but that costs an
LLM call on every question and mostly helps when the model already knows the answer from
training, the case Glowfin is built not to rely on. It is not used for questions.

## Two-stage reranking

The search channels score the question and each chunk separately. A cross-encoder reads them
together, which judges relevance far better but costs more per chunk, so it runs on the
shortlist only, in two stages:

1. **Fast pass.** `cross-encoder/ms-marco-MiniLM-L-6-v2` (`reranker`) scores every candidate,
   reading the question with the chunk's header and its first 2,000 characters.
2. **Precise pass.** `Alibaba-NLP/gte-reranker-modernbert-base` (`precise_reranker`), trained
   on code as well as text, re-scores the best `precise_rerank_top` (10), reading the first
   1,000 characters of each. On the retrieval benchmark it puts the code that answers the
   question in the top 3 for 87% of questions instead of 71%, for about 2 s more per question.

After each pass, the question's weight for each kind of chunk is applied again as a prior, so
docs and tests have to match clearly better than code to beat it. For code and lookup questions,
at most two docs or configuration chunks and two test chunks make the final `top_k_rerank` (8);
the other places go to code, as long as there is enough of it. A question about tests may fill
all but two places with tests, and those two go to the code the tests exercise.

Two corrections cover what the rerankers can't see:

- **Neighbouring parts.** A long definition is indexed in parts, and the fast pass, reading only
  the start of each part, often misses the part that holds the logic (the loop after the
  set-up). The parts directly before and after a part among the best 10 also go to the precise
  pass (three at most), without taking another candidate's place.
- **Quoted text.** When the question quotes exact text and none of the chosen chunks holds it,
  the best chunk that does is put second, since the rerankers read only the start of each chunk.

## Fitting the context budget

The ranked chunks become the excerpts the language model reads, in rank order:

- A chunk that lies entirely inside an excerpt already chosen is skipped.
- A chunk longer than 80 lines is cut to its first 80 lines.
- The total stays within `max_context_tokens` (3,000), estimated at four characters per token,
  so a question fits the rate limits of free LLM tiers. Real token counts run higher for code.
  A chunk that doesn't fit is skipped, and a smaller one further down may still fit. The first
  chunk is always kept.

Each excerpt is shown with its line numbers under a short id (`C1`, `C2`, and so on), which the
model cites. How those citations are checked is in
[Citations and verification](/docs/concepts/answers/).

With `glowfin explain FILE:LINE` (or `focus` in the API), the definition at that line comes
first, followed by code it calls and code that calls it, whatever the search ranks.

## Deep search

When an answer misses part of the question, a deep search reads more. It doubles the candidates
from each channel (`top_k_dense`, `top_k_bm25`), the precise pass (`precise_rerank_top`), the
excerpts kept (`top_k_rerank`) and the context budget (`max_context_tokens`), and adds the
callers and callees of the top candidates. It costs about twice the tokens.

Use `glowfin ask --deep`, `/deep` in `glowfin chat`, `"deep": true` in the API, or **Deep
search** in the web app's question box. When an answer ends with a note about what the code it
read doesn't show, the web app offers **Search deeper** under it.

## Second searches

Glowfin searches again in two situations, without you asking:

- **Follow-up questions.** A short follow-up that refers back ("and where is it called?",
  "what about the tests?") is searched together with the previous question, so "it" finds the
  same code. The last two turns of the conversation also go into the prompt.
- **Not found.** If the excerpts don't hold the answer, the model is told to say so and name up
  to three functions, classes, files or settings that would answer it. Glowfin then searches once
  more with the question and those names, adds the definitions of the names it hadn't shown, and
  asks again, telling the model where the excerpts show each name. A
  reply made only of "Not shown:" notes is treated the same way, searching with what the notes
  name. This happens at most once per question.

If retrieval finds nothing at all, the answer is "No relevant code found in this repository."
and no LLM call is made.

## Related pages

- [Configuration: `[retrieval]`](/docs/reference/configuration/#retrieval) lists every
  retrieval setting and its default.
- [Reading an answer](/docs/getting-started/first-question/) shows deep search and follow-ups
  in use.
- [Project terms](/docs/guides/glossary/) and
  [Large repositories](/docs/guides/large-repos/) help when the right code isn't found.
- [Speed and token use](/docs/concepts/performance/) weighs the settings against each other.
- [Local models](/docs/reference/models/) lists the embedding and reranking models and their
  alternatives.
