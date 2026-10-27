---
title: Run fully offline
description: Set Glowfin up with Ollama so you can index a repository and ask about it with no network connection.
sidebar:
  order: 4
---

In this tutorial you set Glowfin up so that nothing leaves your machine. Glowfin's search and
checking models always run locally; here [Ollama](https://ollama.com) also runs the language
model that writes the answers. You need the network once, to download everything. After that you
index a repository and ask about it with the network switched off.

You need Python 3.11 or later, about 1 GB of disk for Glowfin's models plus room for the Ollama
model, and a repository on disk to ask about.

## 1. Install Glowfin

```sh
pip install glowfin
```

[Installation](/docs/getting-started/installation/) lists the other ways to install it.

## 2. Download Glowfin's local models

```sh
glowfin models pull
```

This downloads the four models Glowfin runs itself (the embedder, two rerankers and the model
that checks answers) from Hugging Face, about 1 GB, into the standard Hugging Face cache
(`~/.cache/huggingface`, or wherever `HF_HOME` points). Each model is pinned to an exact
revision. From now on Glowfin only reads them from that cache.

Check the result:

```sh
glowfin models list
```

Every row should say **downloaded**. If you plan to choose another embedding model or reranker
([Local models](/docs/reference/models/)), change that setting first, then pull, so the model you
will use is the one on disk.

## 3. Install Ollama and a model

Install Ollama from [ollama.com](https://ollama.com) and start it. Its server listens on
`http://localhost:11434`, which is where Glowfin looks by default. Then download a model:

```sh
ollama pull qwen3:8b
```

`qwen3:8b` is the starting point the web app suggests. Any chat model Ollama serves works; use
its name exactly as `ollama list` shows it.

## 4. Point Glowfin at Ollama

```sh
glowfin config set backend ollama
glowfin config set model qwen3:8b
```

Ollama needs no API key. If it runs on another port or machine, set the `OLLAMA_BASE_URL`
environment variable to its address, in your shell or in a `.env` file in the folder you run
Glowfin from. The `endpoint` setting is not used by the `ollama` backend.

## 5. Check the setup

```sh
glowfin doctor
```

The language model line should say that Ollama is running and has the model, and the local
models line that all of them are downloaded. If the model isn't there, `glowfin doctor` prints
the `ollama pull` command to run. With Ollama, `glowfin doctor` only talks to the Ollama server
and to a `glowfin serve` on this machine, so it works offline as well.

## 6. Go offline and index

Switch the network off. Then index a repository that is on disk:

```sh
glowfin index ./path/to/repo
```

Parsing, the full-text index, the symbol table and the embeddings are all built on your machine,
in `~/.glowfin/`.

## 7. Ask

```sh
cd path/to/repo
glowfin ask "how are retries configured?"
```

The question and the code excerpts Glowfin picked go to Ollama on your machine. The answer is
checked like any other: every sentence cites lines that are read again from disk, and sentences
that fail the check are left out, whatever model wrote them.

`glowfin chat`, `glowfin tour`, `glowfin diagram`, `glowfin drift`, the MCP server and the web
app work the same way. `glowfin serve` serves the web app's scripts and fonts itself, so the
browser loads nothing from the internet either.

:::note
Glowfin masks secrets (API keys, tokens, private keys) in code it sends to hosted providers, but
not in code it sends to Ollama, since that stays on your machine. If `OLLAMA_BASE_URL` points at
another computer, the excerpts reach it as they are.
:::

## What still needs the network

Nothing in the steps above, once setup is done. These are the only things that reach out:

- Downloading a model for the first time: Glowfin's models from Hugging Face
  (`glowfin models pull`, or the first command that needs one) and Ollama's models. If a model
  is missing while you are offline, the command stops and asks you to run `glowfin models pull`
  when you are back online.
- `glowfin index` with a clone URL: cloning the repository, and pulling its new commits when you
  index it again. Index a folder on disk instead.
- `glowfin issue` with a link: reading the issue from GitHub. Pass the issue's text with
  `glowfin issue -` instead.
- Installing or upgrading Glowfin.

`glowfin models list` and `glowfin doctor` show at any time whether everything is in place.

:::tip
Glowfin doesn't set Ollama's context length or a limit on the answer's length. A prompt is
Glowfin's instructions plus up to about 3,000 tokens of code (`max_context_tokens`), and twice
that with `--deep`, so make sure the model's context window in Ollama is larger than that.
:::

## Next steps

- [Reading an answer](/docs/getting-started/first-question/): citations, labels and what "not
  found" means.
- [Choosing a language model](/docs/getting-started/models/): the other backends, including
  local servers such as LM Studio.
- [Privacy](/docs/concepts/privacy/): what Glowfin stores and where.
