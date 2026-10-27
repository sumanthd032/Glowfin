---
title: Troubleshooting
description: Find out what is wrong with glowfin doctor, and fix the common errors with keys, models, indexes, answers and the server.
sidebar:
  order: 14
---

Start with `glowfin doctor`: it checks the whole setup and can repair most problems on its own.
The sections after it list the messages you may see, what causes them and what to do.

## Run `glowfin doctor`

```sh
glowfin doctor           # check everything
glowfin doctor --fix     # repair what can be repaired, then check again
glowfin doctor --offline # skip the checks that need the network
glowfin doctor --json    # the same checks as JSON
```

It checks, in order:

| Check | What it looks at |
|---|---|
| Glowfin | The version, Python version and operating system. |
| Settings | Which settings files are read, and which environment variables override them. Fails if a file can't be read. |
| Language model | That the backend has an API key (or an endpoint), then asks the provider for its model list, which costs no tokens. For Ollama, that it is running and has the model pulled. |
| Local models | That every local model is downloaded, and their size on disk. |
| Data | That the data folder is writable, how much it uses, and that at least 2 GB of disk is free. |
| Repositories | Each repository: its folder still exists, the last indexing didn't fail, the index can serve questions, and embedding is finished. |
| Web app | That the web app is built into this install. |
| Server | Whether a `glowfin serve` is running that `glowfin ask` will answer through. |

Each line starts with ✓ (fine), • (for information), ! (a warning) or ✗ (a problem), and
problems come with a `Fix:` line. The command exits with status 1 when there is a problem, so
you can use it in scripts.

`--fix` downloads missing models, indexes again the repositories whose last indexing failed,
rebuilds indexes that can't serve questions, and finishes embedding that was interrupted. Then
it runs the checks again. `--offline` skips the API key check and the running-server check.

## The language model

These messages appear in the web app's briefs and in the terminal. In the web app, the problem
block has an **Open settings** button where that helps.

### "The LLM API key is not configured on the server."

The selected backend has no API key (or, for `openai-compatible`, no endpoint). Save one:

```sh
glowfin config set-key groq      # asks for the key without showing it
```

or set the backend's variable (`GROQ_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
`GLOWFIN_LLM_API_KEY`), or paste it in the web app's **Settings**. In the web app this shows as
"The language model isn't ready". `glowfin doctor` reports it as "No API key for groq." or "No
endpoint is set.".

### "The LLM provider rejected the API key. Check the key for the configured backend."

The provider answered 401 or 403. The key is wrong, revoked or for another provider. Save a new
one with `glowfin config set-key <backend>`. `glowfin doctor` reports this as "groq rejected
the API key.".

### "The configured model is not available from the LLM provider (it may have been retired)."

Providers retire models. The full message goes on: "Set `llm_model` under [generation] in
.glowfin.toml to a current model." The web app shows it as "The language model isn't ready"
(error type `llm_model_unavailable`). Pick a model the provider still serves:

```sh
glowfin config set model openai/gpt-oss-20b
```

`glowfin doctor` warns before you ask: "The key works, but groq doesn't list *model*." See
[Choosing a language model](/docs/getting-started/models/).

### "The language model is rate-limited right now. Please wait a minute and try again."

The provider is limiting requests per minute. Wait and try again. The web app shows "The model
provider is limiting requests".

When the provider's **daily** limit for the model is used up, the message is instead "The
model's daily limit on this provider is used up; it resets within a day. Set another model
(`llm_model` under [generation], or GLOWFIN_LLM_MODEL) to go on now." On Groq, Glowfin first
switches once to `fallback_model` (also on other OpenAI-compatible backends where you set one)
and says so with a notice. See
[Stay within free-tier limits](/docs/guides/free-tier/).

### "Today's LLM token budget (... tokens) is used up."

You set `daily_token_budget` and today's use reached it. Raise it (`glowfin config set budget
<tokens>`, or **Daily token budget** in Settings), set it to 0 for no limit, or wait until
tomorrow. `glowfin usage` shows what was spent.

### "The language model is currently unavailable. Please try again."

Any other provider failure (an outage, a network error). Try again; if it persists, run
`glowfin doctor` and `glowfin -v ask ...` to see the provider's own error.

## Indexes

### "needs rebuild"

`glowfin list` shows **needs rebuild**, the web app shows "This repository needs indexing
again" with an **Index again** button, and questions stop with one of these messages:

- "*name* was indexed with a different embedding model (*old*, now *new*), so its vectors can't
  be compared with new questions." The message names the `embedding_model` setting that keeps the
  old index usable, or the command that rebuilds it.
- "*name* was indexed by an older Glowfin release, before search was upgraded. Rebuild it with:
  glowfin index *folder*"
- "*name* was indexed by a newer Glowfin release. Upgrade Glowfin, or rebuild it with: glowfin
  index *folder*"

Run the command it gives, or `glowfin doctor --fix` to rebuild every such index. See
[Upgrade, move or uninstall](/docs/guides/upgrading/#index-formats).

### "is still being indexed"

`glowfin ask` says "*name* is still being indexed. Try again soon." and the API answers 409
"Repo '*id*' is not ready (status: indexing)". Wait for indexing to finish; the web app shows
its progress.

If nothing is indexing it (the run was killed), `glowfin doctor` says "*name* is marked as being
indexed. If nothing is indexing it, the last run was interrupted." Run `glowfin index <name>`.

### "is already being indexed"

"*name* is already being indexed (by glowfin serve or another glowfin index). Wait for that run
to finish." One repository is indexed by one process at a time. Wait, or stop the other run.

### Embedding isn't finished

A repository can answer as soon as its code is stored; search by meaning fills in afterwards.
If that was interrupted, `glowfin ask` prints "Embedding isn't finished: ..., so code described in
other words may be missed. Finish with: glowfin index *name*", and the web app offers **Finish
indexing**. Running `glowfin index` again embeds only what is missing.

### Indexing failed, or the folder is gone

- "Indexing *name* failed: *error*". Fix the cause, then `glowfin index <name>`, **Try again** in
  the web app, or `glowfin doctor --fix`.
- "*name*'s folder *path* no longer exists." The repository was moved or deleted. Index it again
  from its new place, or forget it with `glowfin remove <name>`.

## Answers

### "Not found in this codebase."

Glowfin found no code that answers the question, so it says so instead of answering from the
model's memory. When nothing relevant comes up at all, the message is "No relevant code found in
this repository.". Try the names the code uses, search wider with `--deep` (or **Search wider**
in the web app), or focus on a definition. See
[Reading an answer](/docs/getting-started/first-question/).

### "No answer could be verified"

Every draft the model wrote cited lines that didn't hold up, even after retries, so nothing
unchecked is shown. The terminal prints the reason for the first rejected sentence. Ask again,
ask more specifically, or try a stronger model.

### Sentences set aside, or "Partly supported"

"N sentences set aside" means some sentences' citations didn't hold up and were left out.
**Partly supported** and **Not confirmed** mean the cited lines don't fully back the sentence:
read the code before relying on it. See [Answers](/docs/concepts/answers/).

## Local models

"Couldn't download the model *name* (*error*). Check your internet connection, then run
`glowfin models pull`." The first run downloads about 1 GB from Hugging Face. Once downloaded,
the models load from the local cache and need no network. `glowfin models list` shows which are
downloaded. See [Run fully offline](/docs/tutorials/offline/).

## The server and the web app

- **The page shows `{"name": "Glowfin", ..., "ui": "not built"}`.** The install has no web app
  (a source checkout). Run `scripts/build.sh`, then start `glowfin serve` again.
- **The port is taken.** Start on another one with `glowfin serve --port 8080`.
- **"Glowfin: unexpected Host header."** You opened the server by a name other than
  `localhost`. Use `http://localhost:8000`, or see
  [Expose the server safely](/docs/guides/exposing-the-server/).
- **"Cross-origin requests to the Glowfin API are not allowed."** A page from another origin,
  or a reverse proxy that rewrites the `Host` header, called the API. See
  [Behind a reverse proxy](/docs/guides/exposing-the-server/#behind-a-reverse-proxy).
- **"This Glowfin server requires an API token."** `GLOWFIN_API_TOKEN` is set. Open
  `/?token=<token>` once in the browser, or send `Authorization: Bearer <token>`.

## Logs

Terminal commands print only warnings and their own output by default. For more:

```sh
glowfin -v index .                 # debug logging and full tracebacks for one command
GLOWFIN_LOG_LEVEL=DEBUG glowfin serve
```

`--verbose` (`-v`) goes before the command name. `GLOWFIN_LOG_LEVEL` takes `DEBUG`, `INFO`,
`WARNING` or `ERROR`; `glowfin serve` logs at `INFO` unless you change it. Logs go to the
terminal (standard error), not to a file. With Docker, read them with `docker compose logs`.

An unexpected error is shown as a short red box with the error and "run with --verbose for the
full traceback". Run the same command with `-v` to see where it came from.

If you report a bug, include the output of `glowfin doctor --json` and the steps that cause it.
Report security problems privately, as the [Security policy](/docs/project/security/) explains.
