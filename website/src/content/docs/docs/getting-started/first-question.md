---
title: Reading an answer
description: What each part of a Glowfin answer means, how far to trust it, and what to do when the code doesn't answer.
sidebar:
  order: 3
---

A Glowfin answer is short, and every sentence of it points at the lines of code it comes from.
This page explains what you see after `glowfin ask` (the web app shows the same parts) and how to
ask questions that get good answers.

## The answer

```text
$ glowfin ask "where are sessions saved to the cookie?"
`SecureCookieSessionInterface.save_session` writes the session into a cookie with
`response.set_cookie` after serializing it with the signing serializer
[src/flask/sessions.py:386-398]. ...
```

Each sentence ends with a citation: a file and a line range. The citation is not just a link:
before a sentence is shown, Glowfin re-reads those lines from disk and checks that they exist,
that they were among the code it searched out for this question, and that the sentence is about
them. A sentence that fails these checks is left out rather than shown with a wrong citation,
so what you read is what the code supports. [Citations and verification](/docs/concepts/answers/)
describes every check.

In terminals that support links, a citation opens the cited line in your editor. Choose the
editor with `glowfin config set editor zed` (or `vscode`, `cursor`, `idea` and others; see
[`[ui]`](/docs/reference/configuration/#ui)).

## The checks under the answer

```text
2 of 3 sentences verified · grounding medium
  weak: It checks the application secret key every time it is called.
```

After the answer, a local checking model reads each sentence against the lines it cites and
labels it:

| Label | Meaning |
|---|---|
| verified | The cited lines support the sentence. |
| weak | Partly supported: read the cited lines before relying on it. |
| not supported | The cited lines don't back the sentence up. Treat it as unconfirmed. |

The grounding level (high, medium, low or none) summarises the whole answer. When every sentence
is verified you see "Every sentence verified". A low score adds a warning to check the cited code.

Below that, **Cited code** lists each cited range with the function or class it's in, and the
last line shows the tokens the answer cost ("From the cache: no tokens used." when the same
question was answered before and the code hasn't changed).

## "Not shown" notes

```text
Not shown: whether this causes a slowdown under many concurrent requests.
```

When the code answers only part of a question, the answer covers that part and a closing note
says what the code it read doesn't show. A question asking *why* something was designed a way,
or *how fast* it is, often gets one: the code shows what happens, rarely the reason or a
measurement. The note makes no claim about the code, so it has no citation.

## When the code doesn't answer

```text
Not found in this codebase.
Try the names the code uses, or search wider with --deep.
```

Glowfin says so instead of letting the model fill the gap from memory. Before it gives up, it
searches once more with the names the model asked for and shows it their code. If you still get
"Not found":

- **Use the code's own words.** "How does `ScriptInfo.load_app` find the app?" beats "how does
  the CLI find my application?". Names in backticks are looked up directly.
- **Search wider** with `--deep`: it reads twice as much code, for about twice the tokens.
- **Check what is indexed.** `glowfin status` shows the languages and files in the index. Code in
  a language that isn't [supported](/docs/reference/languages/), or ignored by
  [your ignore rules](/docs/guides/ignore-files/), can't be found.

"No relevant code found in this repository." means the search itself came back empty, and no
language model was called.

## Asking good questions

- **Ask about this code, not the project's reputation.** "Where is the retry delay computed?"
  works; "is this library production ready?" has no answer in the code.
- **One question at a time.** Answers are two to six sentences, so a narrow question gets a
  complete answer.
- **Name what you know.** A function, a file, an error message in quotes, a `--flag` or a
  setting is searched for exactly.
- **Follow up in a conversation.** `glowfin chat` keeps the last turns, so "and where is it
  called?" knows what "it" is. `glowfin chat --continue` picks up the last conversation, and the
  web app shows the same conversations.

## Other ways to ask

```sh
glowfin ask "..." --json                 # answer, citations and checks as JSON, for scripts
glowfin explain src/flask/cli.py:333     # the function at that line, explained
glowfin guide --out GUIDE.md             # a checked tour of the repository, as Markdown
glowfin check "Sessions expire after 31 days."   # is this statement true of the code?
```

Every command and option is in the [CLI reference](/docs/reference/cli/).
