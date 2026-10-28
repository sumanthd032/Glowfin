# AI policy

AI tools are welcome in Glowfin. You can use them to write code, tests and docs, to debug, or
to understand the codebase. In return, we ask for two things: say when you used them, and stand
behind every line you submit.

These rules cover pull requests, issues, reviews and comments.

## The rules

1. **Say when you used AI.** Fill in the "AI use" section of the pull request template: tick
   whether you used AI tools, name them, and say what each one did (wrote code, wrote tests,
   wrote docs, helped debug, wrote the description). Small uses count too. If you are not sure
   whether something counts, disclose it.

2. **Read and understand everything you submit.** You are the author of your pull request,
   whoever or whatever typed it. Read every line before you open it, run it, and be ready to
   explain any part of it in review. "The AI wrote that" doesn't answer a review question.

3. **Every AI-assisted pull request carries the `ai-assisted` label.** A workflow adds it from
   your answer in the template, and also when your commits or branch show signs of an AI tool,
   such as an `Assisted-by` trailer. Please don't remove it. The label isn't a mark
   against you: it tells reviewers what kind of review the change needs.

4. **A person is responsible for every pull request.** Pull requests opened by an agent that no
   person has read will be closed. If you hand a task to an agent (Copilot, Jules, Codex and so
   on), you review its work and take ownership of it before asking for review.

5. **Write to people in your own words.** Issue reports, pull request descriptions, review
   replies and comments should come from you. Using a tool to fix your grammar or to translate
   is fine.

6. **Check what an AI tool finds before reporting it.** Reproduce a bug yourself and include the
   steps. Unchecked AI-generated reports, security reports above all, will be closed. Security
   problems go through [SECURITY.md](SECURITY.md), never a public issue.

7. **Only submit what you can license.** Contributions are made under the [MIT licence](LICENSE).
   If a tool reproduces a recognisable piece of another project's code, rewrite it or leave it
   out.

## Commit trailers

Add an `Assisted-by:` trailer to each commit made with an AI tool, naming the tool and model:

```text
feat(drift): check agent instruction files

Assisted-by: Claude Code (Claude Sonnet 5.5)
```

Don't add `Co-authored-by` trailers for AI tools: they are not co-authors. If your tool adds one
for itself, replace it with `Assisted-by`.

## What happens when the rules aren't followed

- If the "AI use" section is missing or doesn't match the commits, the **AI use disclosed**
  check fails and a comment explains what to fix. It runs again when you edit the description or
  push.
- If AI use comes to light that wasn't disclosed, or the author can't explain their change, the
  pull request is closed.
- Repeatedly breaking these rules can get you blocked from the repository, as described in the
  [Code of Conduct](CODE_OF_CONDUCT.md).

## Coding agents

Agents working in this repository should read [AGENTS.md](AGENTS.md), which repeats these rules
for them.
