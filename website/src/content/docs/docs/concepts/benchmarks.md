---
title: Benchmarks
description: How well Glowfin answers questions, finds the code behind an issue, searches and catches stale docs, measured on public benchmarks and real projects.
sidebar:
  order: 9
---

Every number on this page was measured by the Glowfin project with the scripts in
[`tests/eval/`](https://github.com/sumanthd032/Glowfin/tree/main/tests/eval), and every
benchmark can be rerun with the [commands below](#rerun-them). Where a public benchmark exists,
Glowfin is measured on it; the others use real open-source projects. All runs use Glowfin's
default settings, on an AMD Ryzen 7 7735HS laptop (16 threads, 12 GB of memory) with no GPU.

## Summary

| What | Benchmark | Result |
|---|---|---|
| Answers about a repository | [SWE-QA](#answers-swe-qa), 48 questions on 4 projects | 63.1 out of 100, against 41.8 for the same model answering alone; better on 38 of 48 |
| Finding the file a fix changed | [SWE-bench Lite](#finding-the-file-a-fix-changed-swe-bench-lite), 63 issues on 8 projects | `glowfin issue` lists a changed file first for 41% of issues and in the first 5 for 70% (searching the whole issue: 24% and 65%) |
| Finding the code behind an issue | [88 closed issues](#finding-the-code-behind-an-issue) of 15 projects | The place to start is in a file the fix changed for 68% of issues (title search: 53%) |
| Search | [184 questions](#search) on 8 projects | The code that answers is shown to the model for 86% of questions |
| Stale documentation | [16 projects](#stale-documentation), every finding checked by hand | 22 problems reported, all of them real |

## Answers: SWE-QA

[SWE-QA](https://huggingface.co/datasets/swe-qa/SWE-QA-Benchmark) (Peng et al., ACL 2026
Findings; Apache-2.0) asks questions about real Python projects. Each question has a reference
answer written from the code at a pinned commit. We took 12 questions from each of Flask, Pylint,
pytest and Requests, spread evenly over each project's 48, and answered every question twice
with the same model, Gemini 3.5 Flash-Lite:

- **Glowfin:** `glowfin ask` on the project checked out at the pinned commit;
- **model alone:** the question by itself, with SWE-QA's own "direct" prompt, so the model
  answers from what it remembers about the project.

A second model, Gemini 3.1 Flash-Lite, scored both answers against the reference answer with
SWE-QA's judging prompt: correctness, completeness, relevance, clarity and reasoning, from 1 to 20
each, 100 in all.

| Project | Glowfin | Model alone | Glowfin better on |
|---|---|---|---|
| Flask | 68.3 | 43.9 | 9 of 12 |
| Pylint | 58.7 | 43.2 | 8 of 12 |
| pytest | 57.2 | 33.0 | 10 of 12 |
| Requests | 68.1 | 47.1 | 11 of 12 |
| **All** | **63.1** | **41.8** | **38 of 48** |

On correctness alone, Glowfin scored 11.9 out of 20 and the model alone 7.2.

- Glowfin answered 47 of the 48 questions. For the other one it said the code didn't hold the
  answer.
- Its answers had 106 sentences. Glowfin's own checks labelled 76 of them verified, 19 partly
  supported and 11 not supported, and showed those labels with the answer.
- A Glowfin answer took a median of 10.9 seconds and 6,753 tokens. 24 answers needed one model
  call, 21 needed two and 3 needed three.

Keep in mind:

- The SWE-QA paper's judge was Claude Sonnet 4.5, so these scores compare with each other, not
  with the paper's tables.
- Twelve questions per project is a small sample. Answering Flask's twelve again moved its score
  by about 5 points either way.
- The answers were made with Glowfin 0.2.0 on 10 December 2026 and scored on 11 December. An
  earlier version scored 48.6 on the same questions with the same judge. Most of the gain came
  from answering from the code that was shown, instead of reporting "not found", when a question
  assumes something the code doesn't have.

## Finding the file a fix changed: SWE-bench Lite

[SWE-bench Lite](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Lite) (MIT) pairs 300
real GitHub issues from 12 Python projects with the commit each issue was filed against and the
patch that fixed it. We use the 63 issues of 8 of those projects: Astropy, Flask, Pylint, pytest,
Requests, Seaborn, Sphinx and xarray. The other four (Django, SymPy, Matplotlib and
scikit-learn, 237 issues) aren't included yet.

For each issue the project is checked out at that commit and indexed, and the issue's text is
given to three methods:

- **Glowfin's issue navigator** (`glowfin issue`), which reads the issue's names, paths and
  stack traces and lists the places to read, in order;
- **title search:** the issue's title, searched with Glowfin's search;
- **text search:** the whole issue as one search query, the usual baseline (SWE-bench's own
  baseline searches it with BM25).

A method scores when a file the fix changed is among the first 1, 3 or 5 files it lists. No
language model is used.

| Method | Changed file listed first | In the first 3 | In the first 5 |
|---|---|---|---|
| `glowfin issue` | 41% | 68% | 70% |
| Title search | 41% | 65% | 71% |
| Text search (the whole issue) | 24% | 54% | 65% |

| Project | Issues | `glowfin issue`, first 3 | Text search, first 3 |
|---|---|---|---|
| Astropy | 6 | 83% | 83% |
| Flask | 3 | 67% | 67% |
| Pylint | 6 | 83% | 33% |
| pytest | 17 | 65% | 53% |
| Requests | 6 | 67% | 67% |
| Seaborn | 4 | 75% | 75% |
| Sphinx | 16 | 62% | 38% |
| xarray | 5 | 60% | 60% |

On these Python projects the navigator does about as well as searching the issue's title, and both put a changed file first far more often than searching the whole issue. By the fifth file the three methods are close. The gap is largest on Pylint and Sphinx, where the navigator puts a changed file in its first 3 far more often than whole-issue search.

For 30 of the 63 issues whose fix changed a test, `glowfin issue` listed a test file the fix changed. Each issue took a median of 10.8 seconds once the project was indexed. Measured with Glowfin 0.2.1 on 11 December 2026.

## Finding the code behind an issue

`glowfin issue` was also measured on 88 closed issues of 15 projects in Go, Python, Rust, Java,
Ruby and TypeScript: Argo CD, Cluster API, Cobra, FastAPI, Flask, Gson, Jekyll, Kueue, mdBook,
Prometheus, Pydantic, Requests, ripgrep, uv and Vite. Each issue is checked against the files the
pull request that fixed it changed.

| Measure | `glowfin issue` | Title search |
|---|---|---|
| The place to start is in a file the fix changed | 68% | 53% |
| A changed file is among the 6 places listed | 85% | 76% |
| Share of the changed files among the places | 74% | 66% |

For 38 of the 70 issues whose fix changed a test, a changed test file was among the tests it
suggested. It took a median of 4.5 seconds per issue, with no language model. It does worst on
ripgrep, uv and FastAPI. Measured on 6 December 2026, before 0.2.0.

## Search

184 questions about 8 projects, each paired with the code that answers it: Glowfin itself,
Flask and Requests (Python), Cobra and Prometheus (Go), Gson (Java), ky (TypeScript) and ripgrep
(Rust). Search runs with no language model, and is scored on where the answering code ends up.

| Project | Questions | Ranked first | In the top 3 | Shown to the model |
|---|---|---|---|---|
| Glowfin | 51 | 55% | 88% | 92% |
| Flask | 18 | 72% | 100% | 100% |
| Requests | 18 | 61% | 89% | 94% |
| Cobra | 18 | 44% | 83% | 89% |
| Prometheus | 25 | 32% | 72% | 84% |
| Gson | 18 | 72% | 78% | 83% |
| ky | 18 | 56% | 78% | 78% |
| ripgrep | 18 | 28% | 44% | 56% |
| **All** | **184** | **52%** | **80%** | **86%** |

"Shown to the model" means the answering code is among the excerpts that go into the prompt,
which average about 2,300 tokens. The code is among the first search candidates for 92% of
questions, and a question takes about 4.7 seconds on this laptop's CPU. Measured with Glowfin
0.2.0 on 10 December 2026.

## Stale documentation

The drift checks that need no language model ran on 16 well-known projects in Go, Python, Rust,
Java, Ruby, JavaScript and C, with 2,517 documentation files and 159,730 statements between them.
Every finding was checked by hand:

- the default report lists 22 problems, and all 22 are real (13 at high confidence, which fails
  CI, and 9 at medium);
- when 96 names the docs mention are renamed in the code, all 96 are reported on the right lines
  with the new name suggested, and 8 of 9 changed defaults are reported, with no other new
  findings;
- with a language model (Gemini 3.5 Flash-Lite), all 9 errors planted in copies of Glowfin's own
  docs are found, with no false alarms on a clean copy.

The details, including the LLM check on large projects, are in
[Documentation drift: how well it works](/docs/concepts/drift/#how-well-it-works).

## Rerun them

Each script's docstring explains the data it needs and every option.

```bash
# Search: indexes the pinned projects, no LLM tokens
./scripts/eval.sh

# SWE-bench Lite: needs the dataset and full-history clones of the projects, no LLM tokens
uv run python -m tests.eval.swebench_eval --data swe-bench-lite-test.parquet \
    --repos DIR --out swebench.json

# Finding the code behind an issue, no LLM tokens
uv run python -m tests.eval.issue_eval --out issues.json

# SWE-QA: spends tokens on an OpenAI-compatible endpoint
GLOWFIN_LLM_API_KEY=... uv run python -m tests.eval.sweqa_eval --datasets DIR --repos DIR \
    --base-url https://generativelanguage.googleapis.com/v1beta/openai/ \
    --model gemini-3.5-flash-lite --judge-model gemini-3.1-flash-lite --out sweqa.json

# Stale documentation, no LLM tokens
uv run python -m tests.eval.drift_realworld --corpus DIR
uv run python -m tests.eval.drift_planted
```

To measure Glowfin on your own repository and questions, see
[Build a personal benchmark](/docs/guides/personal-benchmark/).
