---
title: Build a personal benchmark from rated answers
description: Rate answers as you work, then check with glowfin eval that the code they cited is still found after an upgrade or a settings change.
sidebar:
  order: 11
---

Every answer you rate as useful records a question and the code that answers it. `glowfin eval`
turns those ratings into a check: it searches again for each question and reports whether the
code the answer cited would still reach the LLM. It uses no LLM and costs no tokens, so you can
run it whenever you upgrade Glowfin, re-index, or change a setting.

## Rate answers

In the web app (`glowfin serve`), every answer in a brief has two buttons: thumbs up (**Useful
answer**) and thumbs down (**Not useful**). Choose the same button again to clear the rating.

Questions asked with `glowfin ask`, `glowfin chat` and `glowfin explain` are saved as
conversations too, and appear in the web app's brief history, where you can rate them.

- Rate up answers whose citations point at the right code. That code is what `glowfin eval`
  looks for later.
- Rate down answers that missed. `glowfin eval` lists them so you can look at them again.

Ratings are stored only on your machine, with the conversation.

### Rate through the HTTP API

Scripts can rate an answer on a running `glowfin serve`:

```sh
curl -X POST \
  "http://localhost:8000/api/repos/$REPO_ID/conversations/$CONVERSATION_ID/messages/$MESSAGE_ID/feedback" \
  -H "Content-Type: application/json" \
  -d '{"rating": "down", "note": "cites the old router"}'
```

`rating` is `"up"`, `"down"` or `null` (to clear it). `note` is optional; `glowfin eval` shows it
beside answers rated down. The `/ask` stream's `conversation` and `message` events carry the two
ids, and `glowfin status` shows the repository's id. See
[Conversations](/docs/reference/http-api/#conversations) in the API reference.

## Run the check

From inside the repository:

```sh
glowfin eval
```

Or name the repository with `--repo`. The report starts with three counts over your answers rated
up:

- **cited code still shown to the LLM**: the cited code is among the excerpts an answer would be
  written from. This is the number that matters most.
- **among the 3 best search results**: the cited code ranks in the top 3 after reranking.
- **found by the search at all**: the cited code is among the first search candidates, before
  reranking.

Then it lists:

- **No longer shown to the LLM**: each question whose cited code dropped out, with what it cited
  and the three results found now.
- Answers whose cited code is gone: none of the files or definitions they cite can be found.
- Answers to follow-up questions, which are skipped: their search depended on the earlier
  question, so they can't be searched again on their own.
- **Rated bad**: the answers you rated down, with your notes.

With no rated answers yet, it tells you to rate some in the web app first.

## How answers are searched again

- Each question is searched as a new, single question with the normal search, even if it was
  first asked with Deep search.
- When the repository has moved to a new commit since the answer, each citation follows its
  definition by name to where it is now. A citation whose definition can't be found in exactly
  one place keeps its file and lines, as long as the file still exists.
- Nothing is sent to an LLM. The local models do the searching and reranking.

## Check a change of settings or an upgrade

Save the results before the change and compare them after:

```sh
glowfin eval --json > before.json
# change a setting, then re-index if it needs it
glowfin config set retrieval.max_context_tokens 4000
glowfin eval --json > after.json
```

The JSON has `repo`, `commit` and `summary` (`good`, `bad`, `follow_ups_skipped`, `code_gone`,
`replayed`, `found`, `top3`, `in_context`), then one entry per answer rated up (`question`,
`targets`, `found`, `rank`, `in_context`, `code_gone`, `top`) and one per answer rated down
(`question`, `note`). `found` and `rank` are positions counted from 1, or `null` when the code
wasn't found.

Run it the same way after upgrading (see [Upgrade Glowfin](/docs/guides/upgrading/)). If an
upgrade asks you to rebuild the index, run `glowfin index` before `glowfin eval`.

If answers drop out, ask the question again in the web app and compare the citations. A
project term the search doesn't know may help ([Teach Glowfin your project's terms](/docs/guides/glossary/)),
and so may the settings in [`[retrieval]`](/docs/reference/configuration/#retrieval).

## Export a benchmark suite

```sh
glowfin eval --export my-project.json
```

This writes your answers rated up as a retrieval benchmark suite, in the format of Glowfin's
own benchmark in
[`tests/eval/cases/`](https://github.com/sumanthd032/Glowfin/blob/main/tests/eval/cases): the
repository's `origin` URL (or its folder, without one) and indexed commit, then each question
with the files and lines it cited. Answers whose cited code is gone are left out.

From a checkout of Glowfin's source (see [Contributing](/docs/project/contributing/)), the
benchmark harness can run it. It clones the repository at that commit, indexes it in its own
work folder (`~/.cache/glowfin-eval` by default) and scores every question without LLM tokens:

```sh
cp my-project.json tests/eval/cases/
./scripts/eval.sh --suite my-project --out before.json
# change the code or a setting, then
./scripts/eval.sh --suite my-project --out after.json
./scripts/eval.sh --compare before.json after.json
```

`--suite` takes the file name without `.json`.
