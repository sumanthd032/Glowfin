---
title: Index a large repository or monorepo
description: Keep indexing fast and answers focused on a big codebase by choosing what to index and how.
sidebar:
  order: 2
---

Glowfin indexes large repositories as they are. Prometheus, at 13.6k chunks, indexes in about
five minutes on 16 cores. This page covers the settings that matter at that size: what to
index, how to embed it, how to keep the index current, and how to ask broad questions.

Most settings on this page go in the `[index]` table of `.glowfin.toml` (see the
[configuration reference](/docs/reference/configuration/#index)). After changing one, run
`glowfin index` again.

## Start asking before indexing finishes

```sh
glowfin index ./path/to/monorepo
```

Indexing runs in two phases. Scanning, parsing and building the keyword index, symbol table and
repo map take seconds, even on a large repository. From then on the repository is ready, and
questions find code by its words and names. Embedding, for search by meaning, comes next and is
the slow part. It goes in order of use: code first, then docs and configuration, then tests (when
they are embedded at all). Search by meaning covers more as it goes, and `glowfin status` shows
how far it has got.

Ctrl-C stops indexing safely. The next `glowfin index` embeds only what still has no vector.

## Index the root, then narrow it

:::tip
You can index just the part of a monorepo you work on: `glowfin index services/api`. A subfolder
of a git checkout is treated like the checkout itself: what `.gitignore` hides stays out, the
commit is recorded, and links to your forge point at the right place in the repository.
Indexing the root and narrowing it with `.glowfinignore` works too, and is the better choice
when questions cross folders.
:::

Leave out the parts of a monorepo you don't work on with a `.glowfinignore` file at the
repository root. It uses gitignore syntax:

```text
# Generated clients and test data
api/generated/
testdata/
# A service we don't work on
services/legacy-billing/
```

Dependencies, build output, generated code and lock files are always skipped. See
[Ignore files and folders](/docs/guides/ignore-files/) for the full list and the syntax.

## Choose the languages

By default Glowfin parses fifteen languages. If the repository mixes in languages you never ask
about (build scripts, SQL migrations, a bundled client), list only the ones you want:

```toml
[index]
languages = ["go", "typescript"]
```

Code in other languages is skipped. Docs and configuration files are not affected by this list.
The names to use are in [Supported languages](/docs/reference/languages/).

## Decide on docs and tests

**Docs and configuration** (`include_docs`, on by default) cover README files, `docs/`,
`pyproject.toml`, Dockerfiles, Makefiles, CI workflows and notebooks, so that questions like "how
do I run the tests?" can be answered. Code still comes first for questions about behaviour. Turn
it off only if you never ask about setup; glossary pages are then not read either:

```toml
[index]
include_docs = false
```

**Tests** (`embed_tests`, off by default) are always indexed and found by their words and names,
but they are not embedded for search by meaning. In many projects tests are half of the code,
so embedding them doubles the indexing time. Turn it on if you often ask about tests:

```toml
[index]
embed_tests = true
```

Turning it off again removes the test vectors on the next `glowfin index`.

## Choose the embedding model

The default embedding model, `jinaai/jina-embeddings-v2-small-en`, is small and fast. The
alternative `jinaai/jina-embeddings-v2-base-code` is trained on code and finds the right code
slightly more often (159 against 156 of 184 benchmark questions), but indexes about three times
slower:

```toml
[index]
embedding_model = "jinaai/jina-embeddings-v2-base-code"
```

On a large repository the default is usually the better trade. Questions that name an identifier
don't depend on the embedding model at all: the keyword and symbol searches find those.

Changing the model rebuilds the index on the next `glowfin index`. Embeddings are cached by
content and model, so switching back later only embeds text the cache hasn't seen. The models
are compared in the [models reference](/docs/reference/models/).

## Keep the index current

```sh
glowfin index           # from inside the repository: only files that changed
glowfin index --full    # rebuild everything
```

Re-indexing is incremental. Only files whose content changed are parsed and embedded, and the
chunks of changed and deleted files are replaced. On Glowfin's own repository, re-indexing after
a one-file change takes about 2 seconds. A full rebuild happens only when it has to: after
`--full`, after an upgrade that changes the index format, or after changing the embedding model,
`max_chunk_tokens` or `chunk_overlap_tokens`.

`glowfin status` warns when the checkout has moved on since the last index. To keep an index of
a release next to the working tree, see [Ask about an older version](/docs/guides/older-versions/).

## Ask broad questions with Deep search

A question is answered from a few thousand tokens of code (`max_context_tokens` in
[`[retrieval]`](/docs/reference/configuration/#retrieval), 3000 by default). On a large codebase that can be too narrow for "how does X work from start to finish".
Deep search looks at twice as many candidates, follows callers and callees one step, and gives
the LLM twice as much code, at about twice the tokens:

```sh
glowfin ask "how does a scraped sample reach storage?" --deep
```

In `glowfin chat`, `/deep` turns it on and off. In the web app, the **Deep search** button by
the question box turns it on, and **Search deeper** under an answer asks again with it. Tours
and `glowfin issue` always search this wide. [Reading an answer](/docs/getting-started/first-question/)
explains the "Not shown" notes that suggest a wider search.

## Memory and disk

- The local models are downloaded once, about 1 GB (`glowfin models pull`).
- The models run on the CPU with ONNX Runtime. `jinaai/jina-embeddings-v2-base-code` runs as an
  8-bit export by default. Its full-precision export
  (`jinaai/jina-embeddings-v2-base-code#onnx/model.onnx`) finds the same code on the benchmark
  but needs about 0.6 GB more memory and indexes about 1.4 times slower.
- Indexes live in the data directory, `~/.glowfin/` unless `GLOWFIN_DATA_DIR` says otherwise
  (see [Data directory](/docs/reference/data-directory/)). `glowfin doctor` shows how much space
  it uses and how much is free, and warns when less than 2 GB is free.
- Each indexed version (`glowfin index --ref`) is a separate index on disk. `glowfin remove`
  deletes an index you no longer need; your files stay as they are.
- One repository is indexed by one process at a time.
