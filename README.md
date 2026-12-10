# pyhroff.github.io

Source of my portfolio site, served by GitHub Pages at <https://pyhroff.github.io>.

The static homepage uses `index.html` and `assets/portfolio.css`. The project walkthroughs use `assets/walkthroughs.js` to display published benchmark and validation results. The homepage links to build notes, a résumé, selected work, articles, and browser tools.

## Run locally

```bash
python -m http.server 8000
# open http://localhost:8000
```

## Update

Edit `index.html` for content and `assets/portfolio.css` for presentation. Keep claims and dates tied to the linked evidence. GitHub Pages deploys the default branch.

Link-preview images use `assets/og/card.html` (`?v=home` and `?v=blog`). Render the corresponding PNG at 1200 × 630 when you change the card. When adding a post, update `feed.xml` and `sitemap.xml` and include Open Graph, Twitter card and canonical tags.

## Resume

`resume.pdf` is generated from `resume/resume.html` (A4, one page, single column, selectable text for applicant-tracking systems). To regenerate it, render the HTML to PDF from Chromium, for example with Playwright:
`page.pdf({ format: "A4", preferCSSPageSize: true })`.

## Playground

`playground/` runs the structural tool-poisoning detector from [aisec-suite](https://github.com/Pyhroff/aisec-suite) in the browser with Pyodide (loaded from the jsDelivr CDN), so no server or build step is needed.

- `poison.py` is a vendored copy of `aisec/poison.py`; refresh it with `python playground/sync_detector.py`.
- `glue.py` is the small adapter the page calls; `examples.json` holds the examples, including one the detector misses.
- `python -m pytest playground` checks that each example gives the result the page claims (CI runs this).

## MCP config check

`mcp-check/` runs the config checker from [mcpaudit](https://github.com/Pyhroff/mcpaudit) (`mcpaudit config`) in the browser with the same Pyodide build. The pasted config is written to Pyodide's in-memory file system and checked there; the page's Content-Security-Policy only allows requests to jsDelivr (Pyodide) and, when the visitor asks to pin versions, to the npm and PyPI registries.

- `mcpaudit/` is an unmodified copy of `config.py`, `findings.py` and `__init__.py`, and `config_vectors.json` is mcpaudit's shared test cases. Refresh all four from a local checkout with `python mcp-check/sync_mcpaudit.py /path/to/mcpaudit`; `vendor.json` records the commit and file hashes.
- `checker.py` is the adapter the page calls (`analyze` and `pin`); `app.js` is the page script; `examples.json` holds the examples.
- `python -m pytest mcp-check` runs the shared cases and the examples through the adapter and checks that the vendored files match `vendor.json` (CI runs this).

## RAGTruth numeric grounding check

The [review queue](https://pyhroff.github.io/ragtruth/) includes all saved decisions. See [the reproducibility package](ragtruth/reproduce/README.md) for the original and cleaned scorer, dataset hashes, source-level bootstrap analysis, and automated replay from the pinned public inputs.
