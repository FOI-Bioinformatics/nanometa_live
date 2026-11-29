# Nanometa Live web interface (preview)

A React interface served at `/v2` beside the Dash app, by the same server.
It reads the read-only HTTP API under `/api/v1` and holds no authoritative
state. As of 2026-11-29 it covers the application shell (with the
throughput tile), the Dashboard apart from its export and refresh
controls (verdict banner, waiting banner, alert panel, freshness badge,
figures with the run time, sample table, general alerts, sample list, help
dialog), the Organisms page at `/v2/organisms` (`src/organisms/`, with its
help card and operator guide), the Reports page at `/v2/reports`
(`src/reports/`: live performance, standardized abundance, assembly,
pipeline reports and the embedded MultiQC report) and the Pathogen Report
dialog (`src/report/`), opened from an alert card or an Organisms card, plus
a component catalogue at `/v2/catalogue`. The Dash interface at `/` remains the one to
operate from.

## Commands

Node is the version in `.nvmrc`. Install without lifecycle scripts:

```
npm ci --ignore-scripts
npm run dev        # Vite dev server, http://localhost:5173/v2/; proxies /api to 127.0.0.1:8050
npm run typecheck  # tsc -b, strict
npm run lint       # oxlint
npm test           # vitest
npm run build      # writes ../nanometa_live/web/dist
npm run size       # initial gzip budget: JavaScript 250 kB, CSS 60 kB
npm run gen:api    # regenerate src/api/schema.d.ts from ../docs/api/openapi-v1.json
npm run check:api  # fail when schema.d.ts differs from the committed schema
```

For `npm run dev`, run the Python app on port 8050 with the default server
(not `--debug`, which serves no API).

## Where the build goes

`npm run build` writes `nanometa_live/web/dist/`, which git ignores. The
release job builds it before the wheel and the sdist, and both ship it, so
an installed package needs no Node. Without a build, `/v2` answers 404 with
the build command and the Dash interface is unaffected.

## Rules

- Components render the wording and tones Python sends; only words for a
  boolean (the sample marks) are composed here. No verdict-state or
  run-state literal outside `test/`, `catalogue/`, test files and the
  generated `schema.d.ts` (`tests/test_frontend_contract.py`).
- Server data lives in the TanStack Query cache; events only mark queries
  stale; the selected sample is the URL parameter `sample`, the open
  Pathogen Report the parameter `report` (`alert:<taxid>`,
  `organism:<taxid>` or `watched:<entry_key>`, `src/report/opening.ts`),
  so a reload keeps both; any other `report` text opens nothing.
- One event stream per browser profile, shared with Dash tabs (Web Lock and
  `BroadcastChannel` named `nanometa-sse`).
- Red only for ACTION REQUIRED and watched organisms, green only for an
  earned ALL CLEAR; every data component has loading, empty, stale and
  error states.
- No request leaves the origin: fonts and icons are bundled.
- The browser computes only what a page cannot ask the server for on every
  keystroke or every second. That is three rules, each defined once in
  Python: which loaded rows of the Organisms page pass the filters
  (`src/organisms/filter.ts`), how old a timestamp is
  (`src/components/age.ts`, used by the Organisms page and the Dashboard's
  freshness badge) and how a duration is written
  (`src/components/duration.ts`: the Run Time figure, the waiting banner's
  elapsed time and the throughput tile's stall age), plus sorting a table by
  a number the API sent and comparing the server clock with a time the API
  sent (the waiting banner's `waiting_until`). Their
  tests reproduce every case of `tests/fixtures/api/rules.organism_filter.json`,
  `rules.age_label.json` and `rules.duration_label.json`, which
  `scripts/dump_api_fixtures.py` writes.
- A pipeline report opens in a new tab through the URL the API sends
  (`/api/v1/reports/files/{key}`); the embedded MultiQC report is an
  `iframe` whose `sandbox` allows scripts and nothing else, which the `/v2`
  policy's one frame source (`frame-src 'self'`) permits. The served file
  carries its own sandboxing policy, so it runs in a unique origin.
- An alert card opens its report by the `report_key` the API sends and by
  nothing else; a card without one shows no report control.
- Fixed words a page needs that the API does not send live in its
  `words.ts`; each word Dash writes cites the Dash file, and
  `tests/test_frontend_words_match_dash.py` checks it is there.
- The Organisms page keeps its filters in the URL (`ranks`, `min`, `top`)
  and filters the rows already loaded, without a request.

openapi-typescript needs the TypeScript 5/6 compiler API, which TypeScript 7
lacks: `package.json` overrides its peer to the installed TypeScript, and
`scripts/ts-compat-hooks.mjs` redirects its one `typescript` import to
`@typescript/typescript6`.

More: `docs/developer-guide.md`, section "Frontend (React, preview)".
