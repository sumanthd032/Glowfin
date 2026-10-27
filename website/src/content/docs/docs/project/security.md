---
title: Security policy
description: Supported versions, how to report a vulnerability, and the threat model.
sidebar:
  order: 80
editUrl: https://github.com/sumanthd032/Glowfin/edit/main/SECURITY.md
---

<!-- Copied from SECURITY.md by scripts/gen_docs.py; edit that file instead. -->

## Supported versions

Glowfin is pre-1.0. Security fixes land on `main` and ship in the next patch release of the
latest minor version.

| Version | Supported |
| ------- | --------- |
| 0.2.x   | ✅        |
| < 0.2   | ❌        |

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Report privately through GitHub's
[private vulnerability reporting](https://github.com/sumanthd032/Glowfin/security/advisories/new)
(Security tab → *Report a vulnerability*). Include:

- the Glowfin version (`pip show glowfin`) and how you run it (CLI, `glowfin serve`, Docker)
- steps to reproduce, or a proof of concept
- the impact you expect (what an attacker could read, write or execute)

You can expect an acknowledgement within 3 working days and an initial assessment within 7. Once
a fix is released, the advisory is published with credit to the reporter unless you prefer to
stay anonymous.

## Glowfin's threat model

- **The server is for its owner.** `glowfin serve` binds to `127.0.0.1` by default. It accepts
  only `localhost`-style Host headers (against DNS rebinding) and refuses cross-site requests to
  its API, so a web page you visit can't use it. Before listening on a network address, set
  `GLOWFIN_API_TOKEN`: the API then requires the token (as a bearer token, or a cookie the web app
  gets by asking for it), and `glowfin serve` warns when the token is missing. The bundled
  `docker-compose.yml` publishes the port on `127.0.0.1` only.
- **Indexed repositories are untrusted input.** Glowfin parses files with tree-sitter and never
  runs code from the repository it indexes. The API clones only `https://`, `ssh://` and `git@`
  URLs, and reads files only inside indexed repositories. A way to make indexing run, import or
  write outside the data folder is a vulnerability.
- **Models are data, not code.** The local models are ONNX files downloaded from Hugging Face at
  pinned revisions and loaded with onnxruntime; no model code is executed. After the first
  download they are loaded from the local cache without network access.
- **What leaves your machine.** Your code goes only to the LLM provider you configure: the
  question and the code excerpts chosen for it. Other network use is downloading the models once,
  cloning repositories you add by URL, and reading GitHub issues you point `glowfin issue` at. Secrets found in those excerpts (API keys, tokens,
  private keys) are masked first (`redact_secrets`, on by default). With the Ollama backend
  nothing leaves your machine.
- **API keys stay local.** Keys come from the environment, or from `credentials.env` in your
  settings folder (written with mode 0600 by `glowfin config set-key` or the web app), and are
  sent only to the provider they belong to.
