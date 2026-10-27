# Glowfin website

The landing page and the documentation, built with [Astro](https://astro.build) and
[Starlight](https://starlight.astro.build). It is published to GitHub Pages by
`.github/workflows/pages.yml` on every push to `main` that touches this folder.

## Work on it

Node 22.22 or later:

```sh
cd website
npm ci
npm run dev        # http://localhost:4321/Glowfin/
npm run build      # the static site, in dist/
npm run preview    # serve dist/
```

## Where things are

| Path | What it holds |
|---|---|
| `src/pages/index.astro` | The landing page |
| `src/content/docs/docs/` | The documentation, one Markdown file per page |
| `src/site.mjs` | The repository link, base path, header links and docs sidebar |
| `src/styles/theme.css` | Colours, fonts and docs styling (light and dark) |
| `src/styles/site.css` | The same look for the site's own pages |
| `src/components/` | The headers, the theme switch and the landing page's pieces |
| `src/pages/llms.txt.ts`, `llms-full.txt.ts`, `md/` | Plain-text copies of the docs for language models |

## Generated pages

Parts of the reference (CLI, configuration, environment variables, MCP tools) are generated from
the code, and the changelog, security policy and contributing pages are copied from the files at
the repository root. After changing any of those, regenerate them from the repository root:

```sh
python scripts/gen_docs.py          # rewrite the generated parts
python scripts/gen_docs.py --check  # fail if any is out of date (CI runs this)
```

Edit only outside the `<!-- generated:... -->` markers; the script overwrites what is inside.

## Look

Ink on paper in the light theme and paper on ink in the dark one, monospace headings, square
corners and rules instead of boxes. The lure yellow appears only where Glowfin points at code.
The theme switch keeps the reader's choice under the key Starlight reads, so the landing page and
the docs open in the same theme.

## A stale build cache

After changing `expressiveCode` settings in `astro.config.mjs`, a local rebuild can link a code
stylesheet that no longer exists (code blocks lose their frames). Delete the cache and build
again:

```sh
rm -rf node_modules/.astro .astro/data-store.json dist && npm run build
```
