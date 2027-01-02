# Nanometa Live web interface (preview)

A React interface served at `/v2` beside the Dash app, by the same server.
It reads the HTTP API under `/api/v1` and holds no authoritative state. As
of 2026-12-03 it covers the application shell (with the
throughput tile), the Dashboard apart from its export and refresh
controls (verdict banner, waiting banner, alert panel, freshness badge,
figures with the run time, sample table, general alerts, sample list, help
dialog), the Organisms page at `/v2/organisms` (`src/organisms/`, with its
help card and operator guide), the Reports page at `/v2/reports`
(`src/reports/`: live performance, standardized abundance, assembly,
pipeline reports and the embedded MultiQC report) and the Pathogen Report
dialog (`src/report/`), opened from an alert card or an Organisms card, the
Quality Control page at `/v2/qc` (`src/qc/`, plan 3c: stage strip, guidance,
the Base Quality and Read Statistics cards, the Export QC Report link, the
Sample Breakdown, the four processing charts, the technical statistics and
the help card and dialog), the Taxonomy page at `/v2/taxonomy`
(`src/taxonomy/`, plan 3d: the Sankey and Sunburst with their controls,
caption, legend and notes, and the help section; the Export button is not
on it), the Validation page at `/v2/validation` (`src/validation/`, plan
3e: the shared view and the sequence-matching (BLAST) sub-tab, with the
summary, the result cards, the match-quality chart, the results table, the
per-read detail and both exports; plan 3f: the Genome Coverage sub-tab,
with its summary, cards, the MAPQ filter and depth threshold, the depth
plot, cumulative curve, depth histogram and statistics of one result and
the CSV export, and the Consensus sub-tab, with its statistics and the
FASTA download), and run control in the shell header (`src/run/`, plan 4a:
Start and Stop, the Stop confirmation, the collision dialog with Continue
and "Move existing & start fresh", and a notice region over the foot of the window),
the Configuration page at `/v2/configuration` (`src/configuration/`, plan
4b: every field with Python's words and feedback, the folder dialog,
Apply, Reset, Load, Save for Later and Delete) and the offline switch in
the shell header (`src/run/OfflineSwitch.tsx`), the Watchlist page at
`/v2/watchlist` (`src/watchlist/`, plan 4d: the stats, the quick-start lists,
the Monitored Pathogens table with its search, pages, switches, Enable All
and Disable All, the edit dialog, Remove for a custom species, and the
startup and shared-instances notes, the Watchlist Files section with
import and Download as YAML, Add custom species with its lookup, and Verify
Taxonomy IDs with the validated badge's details), the Preparation page at
`/v2/preparation` (`src/preparation/`, plan 4e: the readiness checklist with
Check Everything and Fix links, the eight preparation stages with their
last records, Run and Run All Steps, the database profile and its override,
the reference genomes with Download, Delete, Remove All and paging, and
Import Genomes with the folder browser's archive mode), plus a
component catalogue at `/v2/catalogue`. Deployment is still Dash only (plan
4f), so the Dash interface at `/` remains the one to operate from for it.

## Commands

Node is the version in `.nvmrc`. Install without lifecycle scripts:

```
npm ci --ignore-scripts
npm run dev        # Vite dev server, http://localhost:5173/v2/; proxies /api to 127.0.0.1:8050
npm run typecheck  # tsc -b, strict
npm run lint       # oxlint
npm test           # vitest
npm run build      # writes ../nanometa_live/web/dist
npm run size       # gzip budgets: initial JS 250 kB, CSS 60 kB; QC 20 kB, Taxonomy 425 kB, Validation 20 kB, Configuration 25 kB, Watchlist 20 kB
npm run gen:api    # regenerate src/api/schema.d.ts from ../docs/api/openapi-v1.json
npm run check:api  # fail when schema.d.ts differs from the committed schema
```

For `npm run dev`, run the Python app on port 8050 with the default server
(not `--debug`, which serves no API).

Under `npm run dev` the page comes from Vite (port 5173), not from the
Python server, so the write guard refuses every write (Start, Stop and the
collision decisions, and the configuration's writes) with 403: the request names port 5173 in `Host` and
`Origin` (code `host`), and the page holds no write cookie, which only the
Python server's `/v2` page sets. Reads work as usual. To exercise writes,
build (`npm run build`) and open the built page the Python server serves at
`http://127.0.0.1:8050/v2/`; after a rebuild, reload that page.

## Where the build goes

`npm run build` writes `nanometa_live/web/dist/`, which git ignores. The
release job builds it before the wheel and the sdist, and both ship it, so
an installed package needs no Node. Without a build, `/v2` answers 404 with
the build command and the Dash interface is unaffected.

## Dependency overrides

`plotly.js` is pinned to exactly 3.5.0, the version Python's plotly bundles
(`tests/test_plotly_versions_agree.py`). It depends on `maplibre-gl ^4.7.1`,
and every maplibre-gl release up to 6.4.0 carries a critical advisory
(GHSA-jrc7-96c5-q579), which fails `npm audit --omit=dev` in the dependency
health workflow. The `overrides` entry in `package.json` therefore moves
`maplibre-gl` to 6.20.0. No maplibre JavaScript is in any chunk: the partial
bundle (`src/charts/plotly.ts`) registers only the Sankey and Sunburst traces,
and only maplibre's stylesheet reaches the build, through the unconditional
CSS import in plotly's `src/registry.js` (the lazy `plotly-*.css` chunk).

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
- The events of one hub tick arrive about a millisecond apart and make
  overlapping queries stale: `src/api/refresh.ts` collects their keys for
  `COALESCE_MS` (30 ms) and reads each query once. An event after that is
  read again. A test that emits an event waits `COALESCE_MS` before it counts
  requests, also when it asserts that there was none.
- One event stream per browser profile, shared with Dash tabs (Web Lock and
  `BroadcastChannel` named `nanometa-sse`).
- Red only for ACTION REQUIRED and watched organisms, green only for an
  earned ALL CLEAR; every data component has loading, empty, stale and
  error states.
- The clock belongs to the text that states an age or a duration
  (`ServerNow` in `src/components/serverClock.ts`), not to a page: a component
  that calls `useServerNow` is drawn again every second with all it holds.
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
- Charts are plain SVG (`src/charts/`: `LineChart`, `BarChart`,
  `Sparkline`), drawn from the numbers the API sends, each with a visually
  hidden table of the same numbers; a value not measured is a gap or a
  missing bar, never a zero. No zoom, pan or image download.
- A figure whose layout Python computes (the Taxonomy page's Sankey and
  Sunburst) is drawn by `src/charts/PlotlyFigure.tsx` from the plotly
  figure JSON the API sends, with the plotly.js 3.5.0 partial bundle
  (`src/charts/plotly.ts`: core, Sankey, Sunburst), one lazy chunk loaded
  only by the routes that draw a figure. The wrapper changes no trace: it
  makes the backgrounds transparent, sets the layout font to the theme's
  text colour, and places the Sankey labels as Dash does
  (`src/charts/sankeyLabels.ts`). The caption, legend and notes are text
  the API sends, drawn beside the figure.
- The Taxonomy page keeps its settings in the URL (`view`, `preset`,
  `levels`, `domains`, `min_reads`, `max_taxa`, `color`, `height`, as text),
  sends them as they are, and shows the settings the response says it
  applied, not the URL's. Every control except the minimum writes the URL
  at once; the minimum is checked as a whole number of at least 1 in at
  most 9 digits before Apply. A new setting is a request; a revisited one
  comes from the query cache.
- The Quality Control page shows bands, statuses and guidance tones by word
  and icon in a neutral or amber tone, never in green or red. Its Sample
  Breakdown and charts cover the whole run whatever sample is selected; the
  charts and the technical statistics are drawn, and `/qc/charts` requested,
  only while their section is open. The table sorts by the numbers the API
  sends (`position`, `status_rank`), a value not measured last.
- The Validation page keeps its view, batch, card filter, card sort and
  chosen per-read result in the URL (`view`, `batch`, `status`, `sort`,
  `read`, as text). The card filter and sort run in the browser over the
  rows the API sent (`status_rank` first, then the chosen number); the
  table sorts by the numbers sent; the per-read table is one server page
  of 50 with no column sort. Statuses are shown by word and icon:
  Confirmed in the neutral tone with a heavier border, Partial, Low
  Confidence and Failed in amber, never green or red. The chart, the table
  and the per-read detail render, and request, only while their section is
  open; the per-read choice is a sample and then one of its results.
  The sub-tab is the URL parameter `tab` (`coverage`, `consensus`; absent
  or unknown is Sequence Matching); the chosen coverage and consensus
  results are `coverage` and `consensus` (the row keys the API sends), and
  the MAPQ filter and depth threshold `min_mapq` and `depth`, written by
  Apply only after the browser has checked them as whole numbers in 0 to
  60 and 1 to 1000 (`rules.coverage_numbers.json`). The coverage tab reads
  only its own route, and the Consensus tab only its own. The
  below-threshold stretches and the cautionary interpretations are amber,
  the good-coverage interpretation neutral, never green or red. An open
  coverage detail is refetched on `results.changed`, `config.changed` and
  `samples.changed`, not on `run.status`.

openapi-typescript needs the TypeScript 5/6 compiler API, which TypeScript 7
lacks: `package.json` overrides its peer to the installed TypeScript, and
`scripts/ts-compat-hooks.mjs` redirects its one `typescript` import to
`@typescript/typescript6`.

More: `docs/developer-guide.md`, section "Frontend (React, preview)".
- Writes go through `src/api/client.ts` `post`, which sends the write
  cookie (`credentials: 'same-origin'`) and reads a 403's sentence. The
  write cookie is set by the `/v2` page itself (HttpOnly, per port); a page
  loaded from a network address, or before a server restart, holds none
  that works, and the 403 sentence says so; the page offers Reload and
  never retries a write by itself.
- Whether Start or Stop is available, and why not, is `/run/status`
  `controls`; the collision description, every refusal (with its `level`,
  which sets its colour) and every job text come from Python. The browser
  decides only which dialog is open and which job it follows, in component
  state, not in the URL. A button that sent a request is disabled until the
  answer.
- Outcomes are notices, not toasts: the notice region, drawn over the foot
  of the window so that a notice moves no page content, shows the job's progress text, then its outcome, politely; a refusal, a
  403 and a failed job assertively. A job's notice takes its colour from
  `job.state`. A run that ends by itself, or by a Stop from another tab, is
  shown by the header's run state, not by a notice.
- The Configuration page renders the view `GET /config` sends: labels,
  help, bounds, options, which fields show for the current values, which
  are enabled in each processing mode, every feedback and refusal sentence,
  the notices and the derived results folder. The browser holds the draft
  (edited values, in session storage, so a tab switch or a reload keeps
  it), checks each number with the shared grammar before Apply
  (`src/configuration/numbers.ts`, held to every case of
  `tests/fixtures/api/rules.config_numbers.json`), and sends only the edited
  keys with the version the draft was based on. A newer version announced
  by `config.changed` marks the draft as based on an older configuration; a
  stale answer replaces the form with the current values. The fields are
  disabled while a write is answered. Advanced groups render no field while
  closed. A path check and a folder listing are asked each time.
- The Watchlist page renders the view `GET /watchlist` sends (stats, lists,
  one server page of 25 entries, every word about an entry and every note).
  Its search and page are the URL's `q` and `page`, sent as text; the
  server normalises them. Every change sends the wanted state, never a flip
  (a list's or an entry's switch, Enable All and Disable All, which act on
  every entry; Disable All first states, in Python's words, how many
  switched-on organisms stop being screened), and the page is read again
  after every answer; `config.changed` marks it stale. While another page
  or search is asked for, the page shown stays drawn (placeholder data), so
  the focus and a write's notice are kept; each dialog returns the focus to
  the control that opened it, or to the table's heading when that control
  is gone. The edit dialog sends the values it
  opened with; a refusal because the entry changed since then refills the
  dialog with the current values and keeps it open. An import, a
  verification and a lookup are jobs (`src/watchlist/jobs.ts`), held in the
  shell (`WatchlistTasksProvider`), so a navigation away and back keeps
  them; after a reload the page takes up a running import or verification
  from `GET /jobs` when it opens. The page follows each through
  `job.progress` and `job.done`, shows its progress, offers Cancel when the
  job can be cancelled, states its outcome and reads the page again when it
  ends. A Save in the edit dialog closes the dialog once the page was read
  again, and an opened list whose entries could not be read again keeps
  them with the not-current mark. An import's file is the request body; the
  replace offer is worded without the folder the server names. An opened
  list reads its entries only while open and draws 25 of them until Show
  all. The Databases choice is the page's state and is sent as it is: with
  none ticked the server says why nothing started. Its write controls stay
  out of the catalogue, as the Configuration page's do: the catalogue is
  served by the real server and holds the write cookie.
- The Preparation page (`src/preparation/`) draws what `GET /preparation`
  sends: each stage's label, level, sentence, details and on-disk fact, the
  database texts, the genome counts and one page of 25 genomes (the list
  choice and page are the URL parameters `genomes` and `genome_page`). A
  stage level is drawn with `prepLevelStyle`: done neutral (green is
  reserved), warnings and failed as cautions. A run, a genome download and
  an import are jobs held in the shell (`PreparationTasksProvider`), taken
  up from `GET /jobs` when the page opens; a delete, the override and Check
  Everything are answered at once. Remove All sends the count its dialog
  showed. The page is read again every 10 s while shown, on
  `config.changed`, and when a job of a kind that can change it ends:
  `src/api/jobEnds.ts` reads `GET /jobs` on `job.done` while a Preparation
  or Watchlist query is held and marks both pages stale only for
  `PAGE_CHANGING_KINDS`. Its write controls stay out of the catalogue.
- The offline switch in the header reads `/run/status` `offline` and writes
  `PUT /config/offline`; its notices follow the run-control notices over the
  foot of the window, never over the verdict strip.
