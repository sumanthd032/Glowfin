# Security Policy

## Supported versions

RepoLens is pre-1.0. Security fixes land on `main` and ship in the next patch release of the
latest minor version.

| Version | Supported |
| ------- | --------- |
| 0.1.x   | ✅        |
| < 0.1   | ❌        |

## Reporting a vulnerability

**Please do not open a public issue for security problems.**

Report privately through GitHub's
[private vulnerability reporting](https://github.com/sumanthd032/RepoLens/security/advisories/new)
(Security tab → *Report a vulnerability*). Include:

- the RepoLens version (`pip show repolens-rag`) and how you run it (CLI, `repolens serve`, Docker)
- steps to reproduce, or a proof of concept
- the impact you expect (what an attacker could read, write or execute)

You can expect an acknowledgement within 3 working days and an initial assessment within 7. Once
a fix is released, the advisory is published with credit to the reporter unless you prefer to
stay anonymous.

## Things worth knowing about RepoLens' threat model

- **The web server has no authentication.** `repolens serve` binds to `127.0.0.1` by default and is
  meant for a single local user. Don't expose it on a shared network without putting an
  authenticating reverse proxy in front of it. The Docker image binds `0.0.0.0` inside the
  container, so only publish its port to `localhost` unless you've done the same.
- **Indexed repositories are untrusted input.** RepoLens parses files with tree-sitter and never
  executes code from the repository it indexes. A way to make indexing run, import or write
  outside the data directory is a vulnerability.
- **The embedding model loads remote code.** `jinaai/jina-embeddings-v2-base-code` is loaded with
  `trust_remote_code=True` from the Hugging Face Hub on first use. Pin or mirror the model if that
  matters in your environment.
- **API keys stay local.** Keys are read from the environment or `.env` and are only sent to the
  provider you configured. Code snippets retrieved for a question are sent to that provider as
  prompt context; use the Ollama backend if nothing may leave your machine.
