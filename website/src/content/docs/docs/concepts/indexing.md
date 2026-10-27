---
title: Indexing
description: Understand what Glowfin reads from a repository, how it turns the code into searchable pieces, and when it rebuilds them.
sidebar:
  order: 2
---

Before Glowfin can answer a question, it builds an index of the repository under `~/.glowfin/`.
This page explains what goes into that index and why, so you can tell what Glowfin is able to
find, how long indexing takes, and which settings change the result.

## What is read

In a git checkout, Glowfin asks git for the file list (`git ls-files --cached --others
--exclude-standard`): tracked files, plus new files that git doesn't ignore. Your
`.gitignore` files and `.git/info/exclude` therefore apply, and build output or local scratch
files never reach the index. Outside git, Glowfin walks the folder instead. Symbolic links are
skipped.

Next, the ignore file (`.glowfinignore` at the repository root, or the name set in
`ignore_file`) and a built-in list of patterns for dependencies, virtual environments, build
output, generated code and lock files are applied. This happens before any file is opened. See
[Ignore files and folders](/docs/guides/ignore-files/) to add your own patterns.

What remains is indexed when it is one of these:

- **Code** in one of the configured `languages`. The supported languages and their file
  extensions are listed in [Languages](/docs/reference/languages/).
- **Docs, configuration and build files**, while `include_docs` is on (the default): Markdown
  and reStructuredText, TOML, YAML, JSON, INI, Dockerfiles, Makefiles, `.env.example`, READMEs,
  CONTRIBUTING and similar text files, `go.mod`, and Jupyter notebooks. These answer questions
  such as "how do I run the tests?" that code alone can't.

Some files are skipped because they are almost never what a question is about:

- binary files;
- code files over 1 MB, docs and configuration over 256 KB, JSON over 32 KB (bigger JSON is
  usually data), and notebooks over 5 MB;
- any file except a notebook with a line longer than 2,000 characters, which only minified
  bundles and generated data have.

From a notebook, only the cells' source is indexed, not their outputs. Each cell keeps its
real line numbers in the `.ipynb` file, so citations to it can be checked like any other.

**Tests are indexed but not embedded by default.** Test files, fixtures and test data are often
half of a project's code, and questions are rarely about them. They stay searchable by words
and names; only search by meaning leaves them out, unless you set `embed_tests = true`. A path
counts as a test when it sits in a folder such as `tests/`, `test/`, `spec/`, `__tests__/`,
`testdata/`, `fixtures/` or `e2e/` (also `test-utils/` or `integration-tests/`), or when the file
is named like `test_*.py`, `*_test.go`, `*.test.ts`, `*.spec.js` or `conftest.py`.

## From files to chunks

Glowfin searches pieces of files, called chunks, rather than whole files. Good chunks matter:
a chunk is the unit that is found, ranked and shown to the language model.

**Code is parsed with tree-sitter.** One pass over each file finds its definitions (functions,
classes, methods, types and so on, each with its name, kind, lines, signature, doc comment and
the definition it sits in), every call, and every import. A definition's lines include its
decorators and the doc comment directly above it.

**Docs and configuration are split into named sections** that behave like definitions:
Markdown and reStructuredText headings, TOML and INI tables, YAML and JSON keys (two levels
deep), Makefile targets, Dockerfile stages, SQL statements that create objects, and notebook
cells. Every chunk is tagged as `code`, `docs` or `config`, which retrieval uses to weigh it
against the question (see [Retrieval](/docs/concepts/retrieval/#question-routing)).

**Chunks follow the syntax tree**, within a budget of `max_chunk_tokens` (512 by default):

- A definition that fits the budget is one chunk, nested definitions included.
- A bigger one is opened up: its header (signature, doc comment) and each nested definition
  are chunked on their own, recursively. A large class becomes its header plus its methods.
- Code between definitions (imports, constants, module set-up) forms chunks of its own, named
  after the constants and variables it declares, so a search for `DEFAULT_TIMEOUT` finds the
  chunk that sets it.
- Small neighbours in the same scope are merged up to the budget, so a run of one-line helpers
  or constants becomes one meaningful chunk instead of several fragments.
- A single definition that is still too big, such as a long function, is cut into consecutive
  parts. Each part ends at a statement boundary (the shallowest bracket depth) in the second
  half of the window, never in the middle of an expression. Parts don't overlap unless you set
  `chunk_overlap_tokens`.

No line is indexed twice, so an excerpt never repeats lines another excerpt already shows. The
token budget is an approximate count (words, numbers and punctuation marks) rather than the
embedding model's own tokenizer, which keeps the sizes stable whatever model you choose.

**Every chunk carries a one-line header** that places it in the repository: its path, the
definition it belongs to and its kind. A later part of a split definition also repeats the
definition's signature and the first sentence of its doc comment, since that part lacks its
start. For example:

```text
src/app/router.py: Router.dispatch (method, part 2 of 3)
def dispatch(self, request: Request) -> Response:
Route a request to the handler registered for its path.
```

The header is embedded, keyword-indexed and shown to the rerankers together with the code, so a
method body is found by its class and file name even when neither appears in the body itself.

## The symbol table and the repo map

The definitions, calls and imports found while parsing are stored in a **symbol table** (one
SQLite database per repository). Glowfin uses it to resolve a call to the definition it calls:
a method of the caller's own object first, then the same file, then through the file's imports,
then an object named after a type that defines the method, then a name defined exactly once in
the repository. Each language's rules are followed, and a link is left out rather than guessed.
A call to a common name such as `get` or `run`, with many definitions, stays unresolved. An
import of another project's code never resolves to this repository, and a language's own global
objects (`JSON.parse()`, `System.exit()`) never reach its code.

The symbol table feeds the symbol-name search channel, labels each citation with the definition
it points into, and supplies the callers and callees used by `glowfin explain`, tours,
diagrams, the issue navigator and the `find_symbol` tool for coding agents.

The **repo map** ranks the repository's files by how much the rest of the code depends on them
(PageRank over the file dependency graph from the symbol table, with tests and examples counting
less), and lists each file's most referenced definitions, in about 1,000 tokens. It is rebuilt
after every index run that changed something. Questions about how a project is organised start
from its most central files, and the web app's suggested starting points and module maps come
from it.

## Search indexes

Each repository has a LanceDB database (embedded, no server) with two tables:

- **Chunks**, with a full-text index (BM25) over two columns. The first holds the header and
  code as identifier-aware words: every identifier is kept whole and also split into its parts,
  all lowercased and stemmed. "handle route" then finds `handleRoute`, and `select_context`,
  `selectContext` and `SelectContext` all meet as one word. The second column holds the path and
  the symbol names, and matches there count double, so a question naming a function ranks its
  definition above the places that call it.
- **Vectors**: one embedding per chunk for search by meaning, made by a local model on ONNX
  Runtime (`jinaai/jina-embeddings-v2-small-en` by default). The header and code are embedded
  together, cut at 1,024 model tokens.

Embeddings are cached on disk, keyed by the exact model weights and the text. A chunk whose text
hasn't changed is never embedded again, even on a full rebuild, and vectors from different
models never mix.

## Searchable first, embedded second

Scanning, parsing and chunking take seconds even on large repositories. Embedding is the slow
part on a CPU. Indexing is therefore done in two phases:

1. The chunks, symbol table and repo map are stored, and the repository is marked ready. From
   this moment it can be asked about: questions are answered from the words, names and exact
   text channels.
2. The chunks are embedded in batches: the code people ask about first, then docs and
   configuration, then tests (only with `embed_tests`). Search by meaning covers whatever is
   embedded so far, and `glowfin status` shows how far it has got.

Stopping a run (Ctrl-C, removing the repository, closing the server) keeps what was stored. The
next run embeds only the chunks that still have no vector. Only one run per repository can be
active at a time: a lock file under `~/.glowfin/locks/` turns away a second `glowfin index` or
server job.

## Re-indexing

Run `glowfin index` again after the code changes. Glowfin compares every file's content hash
with the one it stored last time and parses, chunks and embeds only the new and changed files;
the rows of changed and deleted files are replaced. Indexing a path that is already indexed
updates that repository in place, keeping its id, conversations and drift history.

A full rebuild happens only when:

- the index format changed (a new Glowfin release),
- the embedding model changed,
- the chunking settings changed (`max_chunk_tokens` or `chunk_overlap_tokens`),
- you ask for one with `glowfin index --full`.

Other settings take effect at the next run without a rebuild. Changing `languages`,
`include_docs` or the ignore file adds or removes only the files concerned. Turning
`embed_tests` on embeds the tests' chunks; turning it off removes their vectors.

To index another version of a repository (a tag, branch or commit) beside the current one, see
[Older versions](/docs/guides/older-versions/).

## Index versions

Every index records its format version, the exact embedding model weights that built it and its
chunking settings. Glowfin checks them before answering:

- An index in an older format is rebuilt in full by the next `glowfin index`. Until then, an
  index one format older still answers questions; older ones ask you to rebuild.
- An index built by a newer Glowfin release isn't used: upgrade Glowfin, or rebuild it.
- An index built with a different embedding model isn't used, because its vectors can't be
  compared with the new model's. Either set `embedding_model` back to the model it was built
  with, or index it again.

`glowfin doctor` reports these cases with the command to fix each one, and `glowfin doctor
--fix` rebuilds out-of-date indexes and finishes embedding.

## Related pages

- [Configuration: `[index]`](/docs/reference/configuration/#index) lists every index setting
  and its default.
- [Ignore files and folders](/docs/guides/ignore-files/) and
  [Large repositories](/docs/guides/large-repos/) help you index less, or index faster.
- [Speed and token use](/docs/concepts/performance/) gives measured indexing times.
- [Data directory](/docs/reference/data-directory/) shows where the index is stored.
- [Upgrading](/docs/guides/upgrading/) covers index versions after an upgrade.
