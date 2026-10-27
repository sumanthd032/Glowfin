---
title: Teach Glowfin your project's terms
description: Make questions and issues that use your project's abbreviations and jargon find the code those words stand for.
sidebar:
  order: 7
---

People write "KCP", "CQ" or "admission check" where the code says `KubeadmControlPlane`,
`ClusterQueue` and `AdmissionCheck`. Search by meaning doesn't know a project's own
abbreviations, and plain words don't match code names, so such questions can miss the code they
are about. Glowfin keeps a glossary for each repository: when a question uses a term, the search
also looks for the code names it stands for, and the answer is told what the term means.

Most projects need no setup. Glowfin reads glossary pages and works out many abbreviations from
the code. Add a `[glossary]` table when it misses a term or gets one wrong.

## Add terms to `.glowfin.toml`

Put a `[glossary]` table in the `.glowfin.toml` at the root of the indexed repository:

```toml
[glossary]
KCP = "KubeadmControlPlane"
CQ = "ClusterQueue"
"admission check" = ["AdmissionCheck", "AdmissionCheckController"]
```

- The key is the term as people write it. Quote keys that contain spaces.
- The value is a name the code defines (a function, type, method or other definition), or a list
  of them. `Parent.name` works for a method.
- An abbreviation (a capital letter and then 1 to 5 more capitals or digits, such as `KCP`)
  matches only as written, plural included (`KCPs`). Other terms match in any case, plural
  included.

A term is kept only if the code defines at least one of its names. Otherwise Glowfin drops it and
logs a warning that the term "names nothing the code defines", which catches typos.

Changes to the table apply from the next question, without re-indexing; a running
`glowfin serve` notices the file change too.

:::note
The glossary is read from the repository's own `.glowfin.toml`, so it travels with the
repository: everyone who indexes it gets the same terms. A `[glossary]` table in your
`~/.glowfin/config.toml` is not read.
:::

## Write a glossary page

If the project already has a glossary for people, Glowfin reads it too. It looks at:

- Files named `glossary.md` or `terminology.md` in any letter case (`GLOSSARY.md` too), anywhere
  in the repository. `.mdx` and names such as `glossary.en.md` count as well.
- A section headed "Glossary", "Terminology", "Terms", "Abbreviations" or "Acronyms" in
  `README.md`, `CONTRIBUTING.md`, `AGENTS.md` or `docs/README.md`.

These entry formats are recognised:

```markdown
## Glossary

- **KCP**: Kubeadm Control plane Provider, which manages control plane machines.
- `CQ`: a `ClusterQueue`, which holds quota for workloads.

| Term | Meaning |
|---|---|
| MD | A `MachineDeployment`. |

Admission check
: An `AdmissionCheck` must pass before a workload is admitted.
```

A heading per term with a paragraph under it works too. A term of more than four words is
skipped.

An entry counts when the first paragraph of its definition names code in backticks (up to three
names), or when its leading words spell a type the code defines: "Kubeadm Control plane
Provider" is `KubeadmControlPlane`. For an abbreviation, the type's initials must match it.

Glowfin looks for glossary pages among the indexed files, so they need docs indexing on
(`include_docs`, the default) and must not be excluded by
[ignore patterns](/docs/guides/ignore-files/). Run `glowfin index` after adding or editing one.

## Abbreviations worked out from the code

When a question uses an abbreviation that no table or page lists, Glowfin looks at the code:

1. **What the code calls variables of each type.** If `cq` (or `cqs`) is declared as a
   `ClusterQueue` (`cq *ClusterQueue`, `cq: ClusterQueue`, `ClusterQueue cq =`) at least three
   times, and three times more often than as any other type, `CQ` means `ClusterQueue`.
2. **Otherwise, the initials of the code's types.** Among the types whose initials are the
   abbreviation, the one used in at least two files and three times more widely than any other.

Some abbreviations are left alone: general ones (API, HTTP, PR, CPU, JSON and similar), ones that
are themselves a name in the code, and ones the code uses as a word in its own names (`TAS` in
`TASFlavorSnapshot`). Glowfin works out at most four unlisted abbreviations per question.

## Which source wins

The `[glossary]` table wins over glossary pages, and pages win over what the code suggests. To
correct a wrong guess, list the abbreviation in the table with the right name.

## Where the terms are used

- **Questions** in `glowfin ask`, `glowfin chat`, the web app and the MCP `ask` tool: the search
  also looks for the names, and the answer is told "In this project, KCP means
  KubeadmControlPlane".
- **Search** in tours, the MCP `search_code` tool and [`glowfin eval`](/docs/guides/personal-benchmark/).
- **Issues** in [`glowfin issue`](/docs/guides/issues/) and the bot's `/glowfin where`: a term in
  the issue counts as naming that code. An abbreviation counts as much as a name written as code;
  a term in plain words counts less.

## Check what Glowfin understood

There is no command that lists the glossary. These checks show whether a term works:

1. **Typos in the table** show up as the warning above, printed when a command first uses the
   glossary (for example `glowfin ask`).
2. **`glowfin issue` with a sentence that uses the term.** It costs no tokens, and a place found
   through a term says so in its reasons:

   ```sh
   glowfin issue "KCP rollout stalls after an upgrade"
   ```

   Look for a reason such as ``the issue says KCP (`KubeadmControlPlane`)`` under one of the
   places. If no place mentions the term, Glowfin didn't map it: add it to `[glossary]`.
3. **A question with the term**, such as `glowfin ask "how does KCP scale up?"`. Check that the
   citations point into the code the term stands for.
