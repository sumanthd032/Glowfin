---
title: Ask about an older version
description: Index a tag, branch or commit of a repository and ask questions about the code as it was then.
sidebar:
  order: 4
---

`glowfin index --ref` indexes a past version of a repository as a repository of its own. Answers
about it cite that version's files and are checked against exactly those lines, while your
checkout stays as it is.

## Index the version

From inside the repository:

```sh
glowfin index . --ref v1.2.0
```

`--ref` takes a tag, a branch or a commit. Glowfin prints which commit it resolved, checks that
commit out into its data folder (`~/.glowfin/snapshots/`) and indexes it like any other
repository. Your working tree, current branch and uncommitted changes are not touched.

The checkout is a git clone that borrows your repository's objects instead of copying them, so it
only takes the space of the checked-out files. Sections that are the same as in a version you
indexed before reuse the embeddings already computed, so embedding a second version mostly costs
the parts that changed.

The target can also be an indexed repository's name, which is the way to reach a project Glowfin
cloned from a URL. Give such a version a name of your own, since by default it is named after the
clone's folder, which is an id:

```sh
glowfin index requests --ref v2.31.0 --name requests@v2.31.0
```

In the web app, the form for adding a folder on the **Repositories** page has an optional
**Version** field that does the same.

## Find it by name

The new repository is called `<folder>@<ref>`, for example `myproject@v1.2.0`. Choose another
name with `--name`:

```sh
glowfin index . --ref v1.2.0 --name myproject-1.2
```

`glowfin list` shows it next to the working tree's repository.

## Ask about it

Inside your checkout, commands use the working tree's repository, so name the version:

```sh
glowfin ask "how are retries configured?" --repo myproject@v1.2.0
glowfin chat myproject@v1.2.0
```

To compare versions, ask the same question with each `--repo`. Tours, diagrams and drift checks
take `--repo` in the same way. In the web app, pick the version from the repository list.

## Index it again, or remove it

- A tag or a commit always resolves to the same commit, so indexing it again reuses the same
  checkout and index.
- A branch is fixed to the commit it pointed at when you indexed it. When the branch has moved
  on, indexing it again updates that version in place: Glowfin checks out the branch's new
  commit, indexes the files that changed, and deletes the old checkout. The version keeps its
  name and its conversations.

  ```sh
  glowfin index . --ref main
  ```

`glowfin remove` deletes the version's index, its conversations and the checkout Glowfin made.
Your repository stays as it is.

## Limits

- The repository must be a git repository, and the commit must be in your local clone. A shallow
  clone, or a tag you haven't fetched, gives "is not a commit, tag or branch": fetch it first
  (`git fetch --tags`, or `git fetch --unshallow`).
- Each version is a full index of its own, with the disk space that takes.
- The checkout uses your repository's git objects, so leave the original repository where it is
  while you use the version.

The same is available over HTTP: `ref` in the body of `POST /api/repos`, with `path` (see
[Repositories](/docs/reference/http-api/#repositories) in the HTTP API reference).
