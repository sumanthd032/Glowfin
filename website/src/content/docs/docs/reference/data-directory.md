---
title: Data directory
description: What Glowfin stores on disk, where each file lives, and which parts are safe to delete.
sidebar:
  order: 7
---

Everything Glowfin builds is stored on your machine, in one data folder. Nothing is kept on a
server. The folder is `~/.glowfin` unless `GLOWFIN_DATA_DIR` names another one. A pre-rename
`~/.repolens` is used instead while `~/.glowfin` doesn't exist.

Your settings files and the local models live in two other places, described
[below](#settings-files).

## Layout

```text
~/.glowfin/
├── metadata.db                  SQLite: repositories, files, briefs, drift reports, token use
├── repos/
│   └── <repo-id>/
│       ├── lancedb/             LanceDB tables: chunks (with full-text index) and vectors
│       ├── symbols.db           SQLite: definitions, call sites and imports per file
│       └── repomap.json         the most central files and their key definitions
├── clones/
│   └── <repo-id>/               repositories Glowfin cloned from a URL
├── snapshots/
│   └── <folder>-<ref>-<hash>/   versions indexed with --ref
├── cache/
│   ├── embeddings/              vectors, by content
│   ├── answers/                 saved answers
│   ├── tours/                   saved tours
│   └── drift/                   drift verdicts and what earlier runs decided
├── locks/
│   └── <repo-id>.lock           one indexing run per repository at a time
├── chat_history                 line history of glowfin chat
├── config.toml                  your settings (see below)
└── credentials.env              your saved API keys (see below)
```

`<repo-id>` is the repository's id, shown by `glowfin list` (the first characters are enough
wherever a command takes a repository). Folders and files appear when they are first needed.

## Files and folders

| Path | What it holds |
|---|---|
| `metadata.db` | One SQLite database for all repositories: each repository's name, folder, status, indexed commit, index format and the embedding model that built it; the files indexed and their content hashes; drift reports (the last 20 per repository) and findings dismissed in the web app; conversations (briefs) with every question, answer, citation and rating; tokens used per call, for `glowfin usage` and the daily budget. Its schema upgrades itself in place. |
| `repos/<repo-id>/lancedb/` | The search index. A `chunks` table holds every chunk with its text, path, definition name and line range, and the columns searched by keyword and by name (with a full-text index). A `vectors` table holds each chunk's embedding, filled in after the chunks are searchable. |
| `repos/<repo-id>/symbols.db` | The symbol table: definitions, call sites and imports, per file. Used for callers and callees, the call flow map, tours and definition lookups. |
| `repos/<repo-id>/repomap.json` | The files ranked by how central they are, with their key definitions. Used for the module map, the web app's starting points and questions about the whole repository. |
| `clones/<repo-id>/` | A full clone, for repositories added by URL. `glowfin index <url>` pulls the latest commits before indexing again. |
| `snapshots/` | Checkouts of other versions, made by `glowfin index --ref` or the web app's **Version** field. Each shares git objects with your own repository instead of copying them. |
| `cache/embeddings/` | Embeddings keyed by the text they were computed from, so unchanged code is never embedded twice, even across a full rebuild. |
| `cache/answers/` | Answers keyed by the model and the exact prompt (question and code excerpts). The same question about the same code costs no tokens the second time. **Answer again** in the web app skips it. |
| `cache/tours/` | Tour notes, keyed the same way. |
| `cache/drift/` | Verdicts of the language model on documentation statements, and the memory of earlier runs that lets repeated runs cover statements not checked yet. |
| `locks/` | Lock files that keep two processes (for example `glowfin serve` and `glowfin index`) from indexing the same repository at once. |
| `chat_history` | The question history of `glowfin chat`, where the terminal supports line editing. |

Indexes from older releases may also contain `bm25.pkl` and `graph.db` in `repos/<repo-id>/`.
They are removed when the index is rebuilt.

## Settings files

Your own settings are kept in the config folder: `~/.glowfin` by default (the same folder as the
data), or the folder named by `GLOWFIN_CONFIG_DIR`.

| File | What it holds |
|---|---|
| `config.toml` | Settings written by the web app's **Settings** page and `glowfin config set`. You can edit it by hand; comments are kept. If it doesn't exist, a pre-rename `~/.repolens/config.toml` is read. |
| `credentials.env` | API keys saved from the web app or `glowfin config set-key`, as `NAME=value` lines. Created readable only by you (mode `0600`). |

Environment variables and the project's `.glowfin.toml` take precedence over both. See
[Configuration](/docs/reference/configuration/).

## Model files

The local models are not in the data folder. They are in the standard Hugging Face cache:
`$HF_HOME/hub`, which is `~/.cache/huggingface/hub` by default, one folder per model (for example
`models--jinaai--jina-embeddings-v2-small-en`). Other tools that use Hugging Face models share it.
`glowfin models list` shows which models are downloaded and their size; see
[Local models](/docs/reference/models/).

The Docker image sets `HF_HOME=/data/.cache/huggingface`, so there the models are inside the
data volume.

## In the browser

The web app keeps a few preferences in the browser's local storage, under keys starting with
`glowfin:`: the last repository opened, the open brief tabs per repository, whether Deep search
is on, and recent tour topics. Clearing the site's data resets them; nothing else is lost.

## Safe to delete

- **`cache/`**, any time Glowfin isn't running. Embeddings are computed again on the next index
  (slower), saved answers and tours are asked again (costing tokens), and the next drift run
  starts its statement memory over.
- **`chat_history`**, to clear the `glowfin chat` history.
- **The whole folder**, to start over. Every index, brief, drift report, clone and saved setting
  is gone.

Don't delete a single `repos/<repo-id>/` or `clones/<repo-id>/` folder by hand: the repository
would still be listed. Use `glowfin remove` or **Remove** in the web app, which delete the
repository's rows in `metadata.db` and its folders together. See
[Upgrade, move or uninstall](/docs/guides/upgrading/#remove-a-repository).

## Size

`glowfin doctor` shows how much space the data folder uses and how much is free, and warns when
less than 2 GB is free. `glowfin status <repo>` shows what one repository's index holds.
