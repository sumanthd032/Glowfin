---
title: Upgrade, move or uninstall
description: Upgrade Glowfin and rebuild indexes that need it, come over from RepoLens, move the data folder, remove repositories, and uninstall.
sidebar:
  order: 15
---

Glowfin keeps everything it builds in one data folder (`~/.glowfin` by default), and records in
each index which version of the index format and which embedding model built it. So an upgrade
tells you exactly which indexes to rebuild, and removing Glowfin means deleting a few folders. What's in the folder is listed in
[Data directory](/docs/reference/data-directory/).

## Upgrade

```sh
pip install --upgrade glowfin
glowfin doctor
```

If you installed with pipx or uv, upgrade with that tool instead (`pipx upgrade glowfin`,
`uv tool upgrade glowfin`). `pip show glowfin` and the first line of `glowfin doctor` show the
version you have.

Then:

1. **Restart `glowfin serve`** if it was running. Until you do, `glowfin ask` answers on its
   own, because it only uses a running server of the same version.
2. **Rebuild what needs it.** `glowfin doctor` lists every repository whose index can't serve
   questions any more, and `glowfin doctor --fix` rebuilds them all. `glowfin list` marks them
   **needs rebuild**. See [Index formats](#index-formats).
3. **Check your answers still find their code.** If you rate answers, `glowfin eval` searches
   again for every answer you rated useful and reports whether the code it cited is still found,
   with no tokens. See [Build your own benchmark](/docs/guides/personal-benchmark/).

With Docker, rebuild the image instead; see [Run with Docker](/docs/guides/docker/#update).

## Index formats

Every index records its format version and the exact embedding model that built it. When a new
release changes the layout, the index is reported with the command that rebuilds it, instead of
quietly returning poor results.

| Your index | What happens |
|---|---|
| The current format | Used as it is. `glowfin index` updates only the files that changed. |
| The previous format | Still answers questions. The next `glowfin index` rebuilds it in full. |
| Older (indexes built by RepoLens) | Refused until rebuilt: "*name* was indexed by an older Glowfin release, before search was upgraded. Rebuild it with: glowfin index *folder*" |
| Built by a newer Glowfin | Refused: "*name* was indexed by a newer Glowfin release. Upgrade Glowfin, or rebuild it with: glowfin index *folder*" |
| Built with another embedding model | Refused. The message gives the rebuild command and, when it can, the `embedding_model` value that selects the old model again. |

`glowfin index` also rebuilds in full when the chunking settings change (`max_chunk_tokens`,
`chunk_overlap_tokens`) or when a release changes how code is split into chunks. `glowfin index
--full` forces a full rebuild.

A rebuild is cheaper than the first index: embeddings are cached by content, so only text the
model hasn't seen before is embedded again. Your briefs, ratings and drift history stay, because
the repository keeps its id.

Three ways to rebuild:

```sh
glowfin doctor --fix          # every index that can't serve questions
glowfin index my-project      # one repository, by name, id or folder
```

or **Index again** in the web app, which offers it when a question needs it ("This repository
needs indexing again").

## Coming from RepoLens

Glowfin was called RepoLens before. The package was published as `repolens-rag`; it is now
`glowfin`:

```sh
pip uninstall repolens-rag
pip install glowfin
```

The old names are still read when the new ones are absent, so existing setups keep working:

| Old name | New name |
|---|---|
| `repolens` command | `glowfin` (the old command still runs, with a notice that it will be removed) |
| `.repolens.toml` | `.glowfin.toml` |
| `.repolensignore` | `.glowfinignore` |
| `~/.repolens` (data) | `~/.glowfin` |
| `~/.repolens/config.toml` | `~/.glowfin/config.toml` |
| `REPOLENS_DATA_DIR`, `REPOLENS_LOG_LEVEL` | `GLOWFIN_DATA_DIR`, `GLOWFIN_LOG_LEVEL` |

Rename the files when convenient; the new name wins when both exist.

:::caution
Glowfin uses `~/.repolens` as the data folder only while `~/.glowfin` doesn't exist. Saving a
setting or an API key (from the web app or `glowfin config`) creates `~/.glowfin`, because that
is where `config.toml` and `credentials.env` live, and from then on the data folder is
`~/.glowfin`. To keep your existing indexes in use, set `GLOWFIN_DATA_DIR=~/.repolens`, or move
the folder as described below.
:::

Indexes built by RepoLens use an older format and must be rebuilt once (`glowfin doctor --fix`).

## Move the data directory

To keep Glowfin's data on another disk:

1. Stop `glowfin serve` and wait for any indexing to finish.
2. Move the folder and leave a symbolic link at the old place:

   ```sh
   mv ~/.glowfin /mnt/big/glowfin
   ln -s /mnt/big/glowfin ~/.glowfin
   ```

The link is the simplest way. Repositories that Glowfin cloned from a URL, and versions indexed
with `--ref`, live inside the data folder and are recorded by their full path; through the link
they are still found. Your `config.toml` and `credentials.env`, which are in the same folder by
default, are found too.

To use `GLOWFIN_DATA_DIR` instead of a link, set it (and `GLOWFIN_CONFIG_DIR`, for the settings
files) wherever Glowfin runs: your shell profile, a service file, the Docker Compose file.

```sh
export GLOWFIN_DATA_DIR=/mnt/big/glowfin
export GLOWFIN_CONFIG_DIR=/mnt/big/glowfin
```

Repositories you added as folders of your own keep working. Cloned repositories and `--ref`
snapshots still point at the old path: `glowfin doctor` reports that their folder no longer
exists. Remove them and add them again.

The local models are not in the data folder. They live in the Hugging Face cache (`HF_HOME`,
default `~/.cache/huggingface`), which you can move by setting `HF_HOME`.

## Remove a repository

```sh
glowfin remove my-project        # asks first; --yes skips the question
```

or **Remove** in the repository's menu on the web app's **Repositories** page. This deletes:

- its index (`repos/<id>/` in the data folder);
- its briefs and conversations, drift reports and dismissed findings;
- the clone, if Glowfin cloned it from a URL, or the snapshot, if it was indexed with `--ref`.

A folder of your own is never touched. Cached embeddings, answers and tours are shared by
content and stay in `cache/`.

## Uninstall

1. Remove the package:

   ```sh
   pip uninstall glowfin
   ```

   (or `pipx uninstall glowfin`, `uv tool uninstall glowfin`).

2. Delete the data folder, which holds every index, brief, drift report, cache and clone, plus
   your saved settings and API keys:

   ```sh
   rm -rf ~/.glowfin
   ```

   Also delete `~/.repolens` if you used RepoLens, and the folders set by `GLOWFIN_DATA_DIR` or
   `GLOWFIN_CONFIG_DIR` if you moved them.

3. Delete the local models from the Hugging Face cache, if no other tool uses them. They are the
   folders under `~/.cache/huggingface/hub/` (or `$HF_HOME/hub/`) named after the models in
   [Local models](/docs/reference/models/), for example
   `models--jinaai--jina-embeddings-v2-small-en`.

Files you created in your own repositories (`.glowfin.toml`, `.glowfinignore`, drift baselines)
stay where they are. With Docker, `docker compose down -v` removes the container and its volume
with everything in it.
