# Developer guide

Extension points, callback patterns, testing, and contribution notes for
Nanometa Live. For the full architectural reference -- directory layout,
data flow, watchlist system, validation pipeline, offline deployment --
see [`CLAUDE.md`](../CLAUDE.md).

## Technology stack

- **Frontend**: Dash 4.x, Plotly 6.x, Dash Bootstrap Components, dash-ag-grid
- **Web interface (preview, `/v2`)**: React 19, TypeScript, Vite, Mantine,
  TanStack Router and Query, served by FastAPI beside Dash (see
  "Frontend (React, preview)" below)
- **Data processing**: pandas, NumPy
- **Backend**: nanometanf (Nextflow pipeline)
- **Configuration**: YAML files

## Key Components

### App Setup (`app/app.py`)

Creates the Dash application with:
- Layout structure (tabs)
- Intervals (update-interval, countdown-tick)
- Data stores (app-config, backend-status, selected-sample)
- Clientside callbacks (timer)

### Core Callbacks (`app/callbacks.py`)

Central callbacks shared across tabs:
- `update_backend_status()` - Poll pipeline status
- `update_available_samples()` - Detect samples from output
- `update_elapsed_time()` - Display elapsed time
- `update_pipeline_stage_display()` - Show current stage

### Backend Manager (`core/workflow/backend_manager.py`)

Manages pipeline lifecycle:
- `setup_project()` - Prepare directories and config
- `start()` - Launch pipeline
- `stop()` - Terminate pipeline
- `get_status()` - Query current state

### Nextflow Manager (`core/workflow/nextflow_manager.py`)

Wraps Nextflow execution:
- Builds command line from config
- Runs pipeline in background thread
- Parses trace.txt for progress
- Monitors batch statistics

### Parameter Mapping (`core/config/parameter_mapping.py`)

Converts GUI config to Nextflow parameters:
- `detect_input_mode()` - Determine input structure
- `generate_samplesheet()` - Create input CSV
- `create_nextflow_params()` - Build param dict

### Data Loaders (`core/utils/data_loaders.py`)

Re-export hub that provides backward-compatible imports. The actual loading logic
is split across category-specific modules:
- `classification_loaders.py` - Kraken2 report parsing (`load_kraken_data()`)
- `qc_loaders.py` - FASTP/SeqKit/NanoPlot QC loading (`load_fastp_data()`, `load_nanoplot_stats()`)
- `validation_loaders.py` - BLAST/minimap2 validation loading (`load_validation_data()`)
- `canonical_loaders.py` - Waterfall loading: tries canonical JSON first, falls back to raw files
- `loader_utils.py` - Shared cache, file stability checks, and mtime tracking

## Adding a New Tab

### 1. Create Layout

```python
# app/layouts/my_layout.py
from dash import html, dcc
import dash_bootstrap_components as dbc

def create_my_layout():
    return dbc.Container([
        dbc.Row([
            dbc.Col([
                html.H4("My New Tab"),
                dcc.Graph(id="my-plot"),
            ])
        ])
    ], fluid=True)
```

### 2. Create Callbacks

```python
# app/tabs/my_tab.py
from dash import Dash, Input, Output, State
from nanometa_live.core.utils.data_loaders import load_kraken_data

def register_my_callbacks(app: Dash):
    @app.callback(
        Output("my-plot", "figure"),
        Input("update-interval", "n_intervals"),
        [State("selected-sample", "data"),
         State("app-config", "data")]
    )
    def update_my_plot(n_intervals, sample, config):
        main_dir = config.get("main_dir", "")
        data = load_kraken_data(main_dir, sample)
        # Create visualization
        fig = create_figure(data)
        return fig
```

### 3. Register in App

```python
# In app/app.py
from nanometa_live.app.layouts.my_layout import create_my_layout
from nanometa_live.app.tabs.my_tab import register_my_callbacks

# Add tab to layout
dbc.Tab(
    label="My Tab",
    tab_id="my-tab",
    children=create_my_layout()
)

# Register callbacks
register_my_callbacks(app)
```

## Callback Patterns

### Standard Data Update

```python
@app.callback(
    Output("plot", "figure"),
    Input("update-interval", "n_intervals"),
    [State("selected-sample", "data"),
     State("app-config", "data")]
)
def update_plot(n_intervals, sample, config):
    if not config:
        return empty_figure()

    data = load_data(config["main_dir"], sample)
    return create_figure(data)
```

### Prevent Update When Not Running

```python
from dash import no_update

@app.callback(
    Output("data-store", "data"),
    Input("update-interval", "n_intervals"),
    State("backend-status", "data")
)
def update_data(n_intervals, status):
    if not status or not status.get("running"):
        return no_update
    return load_latest_data()
```

### Multiple Outputs

```python
@app.callback(
    [Output("plot1", "figure"),
     Output("plot2", "figure"),
     Output("table", "data")],
    Input("update-interval", "n_intervals"),
    State("app-config", "data")
)
def update_all(n_intervals, config):
    data = load_data(config["main_dir"])
    return (
        create_plot1(data),
        create_plot2(data),
        data.to_dict("records")
    )
```

### Clientside Callback (for performance)

```python
app.clientside_callback(
    """
    function(n_intervals, interval_ms) {
        var remaining = Math.ceil(interval_ms/1000 - (Date.now()/1000 % (interval_ms/1000)));
        return "Next: " + remaining + "s";
    }
    """,
    Output("countdown", "children"),
    [Input("countdown-tick", "n_intervals"),
     Input("update-interval", "interval")]
)
```

## Adding a New Data Loader

Place new loaders in the appropriate category-specific module under `core/utils/`,
or create a new module if the data type does not fit an existing category.
Then re-export the function from `data_loaders.py` for backward compatibility.

```python
# core/utils/my_loaders.py

def load_my_data(main_dir: str, sample: str = None) -> pd.DataFrame:
    """
    Load custom data from output directory.

    Args:
        main_dir: Pipeline output directory
        sample: Sample name or "All Samples" for aggregated

    Returns:
        DataFrame with loaded data
    """
    data_dir = os.path.join(main_dir, "my_output")

    if sample is None or sample == "All Samples":
        files = glob.glob(os.path.join(data_dir, "*.txt"))
        dfs = [pd.read_csv(f, sep="\t") for f in files]
        if not dfs:
            return pd.DataFrame()
        combined = pd.concat(dfs, ignore_index=True)
        return combined.groupby("key").agg({"value": "sum"})
    else:
        sample_file = os.path.join(data_dir, f"{sample}.txt")
        if os.path.exists(sample_file):
            return pd.read_csv(sample_file, sep="\t")
        return pd.DataFrame()
```

Then add the re-export in `data_loaders.py`:

```python
from nanometa_live.core.utils.my_loaders import load_my_data  # noqa: F401
```

## Frontend (React, preview)

A second interface is being built in React beside the Dash app
(decision records 0011 to 0013 in `docs/decisions/`). It is served at `/v2`
by the same server, reads the HTTP API under `/api/v1` (see
`docs/api-reference.md`, "HTTP API (v1)"). Since plan 4a it also changes
state, through guarded write routes: run control (plan 4a), the
Configuration page (plan 4b), Export (plan 4c), the Watchlist page
(`/v2/watchlist`, plan 4d, 2026-12-04), the Preparation page
(`/v2/preparation`, plan 4e), the Deployment page (`/v2/deployment`, plan 4f),
and Acknowledge, on-demand validation and the star of the Organisms page
(plan 4g, 2026-12-10). Plan 4g completes Phase 4 of the migration. As of
2026-11-30 it covered the application shell (run state, throughput tile,
verdict strip, readiness, sample selector), the Dashboard tab apart from its
help, export and refresh controls (verdict banner, waiting banner, alert
panel, freshness badge, figures with the run time, sample table, general
alerts, sample list; plan 3b), the Organisms page (`/v2/organisms`, plan 3a),
the Reports page (`/v2/reports`, plan 3b), the Quality Control page
(`/v2/qc`, plan 3c, 2026-11-29) and the Taxonomy page (`/v2/taxonomy`,
plan 3d, 2026-11-30), plus a component catalogue at `/v2/catalogue`.
The Dash interface at `/` remains the one to operate from.

### Layout

```
frontend/
|-- package.json, package-lock.json   # npm only; the lock file is committed
|-- vite.config.ts                    # base /v2/, build into ../nanometa_live/web/dist
|-- .nvmrc                            # the Node version CI uses
|-- scripts/                          # check-api, bundle-size check, TypeScript 6 shim for gen:api
`-- src/
    |-- api/          # typed client, query keys and hooks, shared event stream, connection state
    |   `-- schema.d.ts   # generated from docs/api/openapi-v1.json; never edited by hand
    |-- shell/        # top bar: run state, header status, verdict strip, readiness, sample selector
    |-- dashboard/    # Dashboard page: verdict, alert panel, figures, sample table, general alerts; words.ts
    |-- organisms/    # Organisms page: summary, watched section, cards, filters, table, export; words.ts
    |-- reports/      # Reports page: live performance with the read trend, abundance, assembly, pipeline reports, MultiQC; words.ts
    |-- qc/           # Quality Control page: stage strip, guidance, two cards, Sample Breakdown, charts, technical lines, help; words.ts
    |-- taxonomy/     # Taxonomy page: controls, Sankey or Sunburst with caption, legend and notes, help; words.ts
    |-- watchlist/    # Watchlist page: stats, quick start, entry table, edit and Remove dialogs, files, import, verify, add species; words.ts
    |-- charts/       # LineChart, BarChart, Sparkline (plain SVG); PlotlyFigure, plotly.ts, sankeyLabels.ts
    |-- components/   # StateFrame / QueryFrame (loading, empty, stale, error), Count, marks
    |-- theme/        # design tokens (one file for both themes), tone -> colour and icon
    |-- catalogue/    # /v2/catalogue: every component in every state, from fixtures
    `-- test/         # vitest setup, render helpers, stream fakes, fixture loader
```

The build output, `nanometa_live/web/dist/`, is git-ignored and ships in the
wheel and the sdist (`pyproject.toml` package data, `MANIFEST.in`).
`nanometa_live/web/__init__.py` (`dist_dir`, `frontend_built`,
`BUILD_COMMAND`) imports only the standard library, because the Dash app
imports it.

### Commands

Run them in `frontend/` (or with `npm --prefix frontend ...`). Node is the
version in `frontend/.nvmrc`. Install with lifecycle scripts disabled:

```bash
npm ci --ignore-scripts
npm run dev          # Vite dev server; it printed http://localhost:5173/v2/ (2026-11-27)
npm run typecheck    # tsc -b, strict
npm run lint         # oxlint
npm test             # vitest (jsdom)
npm run build        # writes ../nanometa_live/web/dist
npm run size         # gzip budgets: initial JS 250 kB, CSS 60 kB; QC 20 kB, Taxonomy 425 kB, Validation 20 kB, Configuration 25 kB, Watchlist 20 kB
npm run gen:api      # regenerate src/api/schema.d.ts from docs/api/openapi-v1.json
npm run check:api    # fail when schema.d.ts differs from the committed schema
```

`npm run dev` proxies `/api` to `http://127.0.0.1:8050`, so run the Python
app on port 8050 with the default server, for example
`python -m nanometa_live.app --main_dir /path/to/results --port 8050`. Not
with `--debug` or `NANOMETA_SERVER=werkzeug`: those run the Werkzeug server,
which serves no API. typecheck, lint and test must pass before a commit
that touches `frontend/` (a convention; nothing enforces it locally). The
CI job `frontend` (`tests.yml`) runs typecheck, lint, test, build, size and
check:api on pushes and pull requests to `main` and `dev`; it has not run
on GitHub yet.

### Components render; Python decides

A component shows text and chooses colour and icon; it does not decide what
a state is or how it is worded. Verdict titles, subtitles, attribution
phrases, header details, readiness labels, validation badge words and
read-support labels come from the API and are rendered verbatim and
completely (no truncation; the one-line verdict strip may ellipsise and
then carries the full text in `title`). Colour follows the `tone`, `color`
and `level` fields. `tests/test_frontend_contract.py` fails when a file
under `frontend/src/` outside `test/`, `catalogue/`, `*.test.ts(x)` and
`schema.d.ts` contains a verdict-state or run-state literal.

Worked example from Phase 2. The plan specified a readiness badge reading
"passed/total checks". The Dash pill had replaced that form with
"N blocking" and "N warnings", because operators had read "17/25 checks" as
seventeen failures. Which count to name is a decision, so it was moved into
Python: `readiness_badge` (`viewmodels/readiness.py`) returns `label`,
`level` and `note`; the Dash pill renders from it, `/run/readiness` sends it
as `badge`, and the React `ReadinessBadge` shows `label` as sent and picks
its colour and icon from `level`. A browser copy of the older rule would
have brought the misreading back on the new screen only.

Other rules the code relies on:

- The browser holds no authoritative state. Server data lives in the
  TanStack Query cache; an event only marks queries stale (`INVALIDATES` in
  `src/api/events.ts`); the selected sample is the URL parameter `sample`,
  carried as literal text.
- One event stream per browser profile, shared with Dash tabs through the
  Web Lock and `BroadcastChannel` named `nanometa-sse`. The page reports
  `live`, `polling` or `lost` (`src/api/connection.ts`) and, without a
  stream, probes `GET /api/v1/health` every 10 s.
- Red only for ACTION REQUIRED and watched organisms, amber for not
  measured or caution, green only for an earned ALL CLEAR; every state has
  an icon and a word as well as a colour.
- Every data component has a loading, empty, stale and error state
  (`StateFrame`, `QueryFrame`); "no data yet" and "measured, nothing found"
  never share wording.
- No request leaves the origin: fonts and icons are bundled, and `/v2` is
  served with `Content-Security-Policy: default-src 'self'; ...;
  frame-src 'self'`. The last source is for the Reports page's embedded
  MultiQC report, an `iframe` with `sandbox="allow-scripts"` only; every
  pipeline report the API serves carries its own sandboxing policy
  (`REPORT_FILE_HEADERS` in `core/utils/reports_loader.py`), so it runs in a
  unique origin, cannot call the API with the operator's cookies and loads
  nothing from outside.

### How a new field reaches the screen

1. Add the field to the view model in `nanometa_live/viewmodels/` (a plain
   dataclass or function; no pydantic there) and to the response model in
   `nanometa_live/api/models/<page>.py` (one module per page since plan 3b;
   the package re-exports them). Additions only: v1 never removes or
   renames a field.
2. `python scripts/dump_openapi.py` rewrites `docs/api/openapi-v1.json`
   (`tests/test_api_openapi_snapshot.py` fails until it is run).
3. `npm --prefix frontend run gen:api` rewrites `src/api/schema.d.ts`
   (`npm run check:api` in CI fails until it is run).
4. `python scripts/dump_api_fixtures.py` rewrites `tests/fixtures/api/`
   (`tests/test_api_fixtures.py` fails until it is run). Review the
   difference and commit the files with the change.
5. Render the field in the component, with a vitest test that loads a
   fixture (`fixture('alerts', 'one_critical')` from `src/test/fixtures.ts`).
6. The catalogue shows every fixture in `tests/fixtures/api/index.json`;
   add an entry in `src/catalogue/entries.tsx` only for a state that no
   fixture produces.

### Adding a fixture

Each fixture is one JSON response body built by
`scripts/dump_api_fixtures.py` through the real view models and response
models, and no state wording is written in the script. The verdict
fixtures give the functions that read a results tree constructed inputs;
the alert and readiness fixtures are built on a temporary results tree,
and the readiness ones run the real `ReadinessChecker` methods on it. To add one, add a
case to the builder of its group (`verdict_cases`, `alert_fixtures`,
`run_status_fixtures`, `sample_fixtures` or `readiness_fixtures`), run
`python scripts/dump_api_fixtures.py` and commit the new file together with
the rewritten `index.json`. `python scripts/dump_api_fixtures.py --check`
exits 1 while the committed files differ. Name a fixture that a frontend
test or the catalogue depends on in `test_the_required_fixture_names_exist`
(`tests/test_api_fixtures.py`).

### Adding a data page

The Organisms page (plan 3a) set the pattern for the pages of Phase 3. A page
has five parts, each with a fence.

1. **A view model** in `nanometa_live/viewmodels/<page>.py`: plain
   dataclasses and a `gather_<page>(config=..., sample=..., main_dir=...)`
   that loads through the existing loaders and decides every state, count
   and word once. The Dash tab renders from it (`app/tabs/organisms_render.py`
   is the example), so the two interfaces cannot state different things.
   It never raises: a missing folder, a sample without output, a sample not
   measured and a failed load are states with words. A test copies today's
   Dash decision as an oracle (`tests/test_viewmodels_organisms.py`) and a
   dual-rendering test compares Dash's components with the API's JSON
   (`tests/test_organisms_dual_rendering.py`).
2. **A route computed in the request thread** (`api/organisms.py`). It reads
   `hub.snapshot()` once, passes the snapshot's `results_dir` to the view
   model, and looks a sample name up in `snap.samples` before any loader
   (`_find_sample`; an unknown name is 404). Nothing is added to a hub tick:
   `tests/test_api_organisms.py::test_the_hub_tick_is_not_touched` fails when
   a tick calls the view model. An unexpected exception is the view's
   `error` state, logged once per message, never HTTP 500. Response models
   go in `api/models/<page>.py` with a test that they carry exactly the
   dataclasses' fields (`test_models_carry_exactly_the_dataclass_fields`).
   A number from the URL (a taxid, an entry key) is used only after it is
   found in the view it belongs to, as a sample name is
   (`tests/test_api_dashboard.py::test_unknown_taxid_is_404_and_calls_no_loader`).
   A computation that has a history or costs more than a few milliseconds
   per request is memoised per (results folder, freshness epoch, inputs) in
   one module-level memo with a lock per key, wired into
   `clear_all_loader_caches` and `scripts/perf/instrument.reset_caches`
   (`tests/test_cache_inventory.py` is the fence): plan 3b's general alerts
   (`viewmodels/notices.py`), sample table (`viewmodels/dashboard.py`) and
   taxpasta table (`core/utils/taxpasta_loader.py`) are the examples.
3. **Fixtures and rule case files.** Add the page's responses to
   `scripts/dump_api_fixtures.py` (see "Adding a fixture"). Whatever the
   browser computes itself (for this page: which loaded rows pass the
   filters, and how old a timestamp is) has one definition in Python and a
   generated case file (`tests/fixtures/api/rules.<name>.json`); a vitest
   test must import the file and reproduce every case
   (`tests/test_frontend_contract.py::test_shared_rules_have_a_case_test`).
   State the rule's grammar in the docstring: the case file checks the
   browser only on the inputs it holds.
4. **A words file** (`frontend/src/<page>/words.ts`) for the fixed words
   the response does not carry (headings, labels, column names). Each word
   Dash writes is reproduced exactly under a `// dash: <file>` line;
   `tests/test_frontend_words_match_dash.py` fails when the text is not in
   the cited file. Words Dash does not write go in `OWN_WORDS` with a reason
   (the same test refuses Dash text there). Anything that is a decision
   (which count, which state, a sentence about the data) comes from Python.
5. **A parity checklist** (`docs/parity/<page>.md`, format in
   `docs/parity/README.md`): one row per thing the operator sees or relies
   on in the Dash tab, with a status and the test that shows it.
   `tests/test_parity_checklists.py` checks that each cited test exists and
   runs, and refuses an `open` row once the front matter says
   `state: complete`. List every difference from the Dash tab in its
   "Differences" section.

The page's view state (sample and filters) is in the URL; its query key
includes the sample, and events only invalidate (`INVALIDATES`). Decimal
quantities travel as a number and as text (`abundance`, `abundance_text`).

### Adding a write route

Plan 4a (run control) set the pattern for the routes of Phase 4 that change
state. A write route has four parts, each with a fence.

1. **The write guard.** Register the route with
   `dependencies=[Depends(require_write)]` (`api/write_guard.py`) and before
   the Dash mount at "/". The guard checks the loopback peer, the `Host`
   allow-list, the `Origin` and the per-port cookie, and answers 403 with a
   sentence (`docs/api-reference.md`, "The write guard").
   `tests/test_write_guard.py::test_every_api_write_route_takes_the_guard`
   walks every non-GET `/api/v1` route and fails on one without the guard.
   Tests write through a client with a loopback peer that loaded `/v2/`
   first (the fixture `make_rig` in `tests/test_api_run_control.py`).
2. **A plan function** in `nanometa_live/viewmodels/` that decides what the
   write does, for Dash and the API alike, from the server's state, never
   from the browser's copy: `plan_start`, `plan_stop` and `run_controls`
   (`viewmodels/run_control.py`) are the example. It returns a refusal
   (title, sentence, `code` and `level`), a description to confirm (the
   collision, with a `key` the confirmation sends back), or the action. A
   confirmation is decided again in full; when what the dialog showed
   changed, the answer is the new description, never an action on the old
   one. The plan reads the backend through its methods and imports neither
   pydantic nor FastAPI (`tests/test_viewmodels_run_control.py::test_the_module_imports_no_web_framework`).
   Dash's callback calls the same function and renders its words; a
   dual-rendering test compares the two
   (`tests/test_run_control_dual_rendering.py`).
3. **A route that answers within the request.** The route reads one
   `hub.snapshot()`, calls the plan, and starts the long work elsewhere (for
   run control, the backend's start or stop transition). It answers 202
   with a job, 409 with a refusal or a description, or 403 from the guard;
   never 500 and never 422 (a body that cannot be read is a refusal with a
   sentence; an exception while deciding is a refusal naming its type,
   logged once per message). A sentence built from an exception's text
   keeps its prefix and says "see the log" (`api/run_control.outcome_sentence`).
   The suite pins the time to answer with a backend whose work blocks
   (`tests/test_api_run_control.py::test_the_write_routes_answer_within_200_ms`)
   and that the route adds nothing to a hub tick
   (`::test_routes_add_nothing_to_the_tick`).
4. **A job** for the long part (`api/jobs.py`, `JobManager.submit(kind,
   fn)`). `fn(report)` calls `report(text)` for progress and returns the
   outcome sentence; raising `JobFailed(sentence)` ends it failed with that
   sentence, any other exception with its type only. The manager publishes
   `job.progress` (throttled to one per 250 ms, the last text of a burst
   included) and `job.done` through the hub's ordered publish path, and keeps
   a record for 10 minutes after it ends, at most 50. **Lock rule:** never
   call `report()` while holding a lock the hub tick reads (the backend's
   status and transition locks, the configuration service's data lock, the readiness
   service's): a
   job event is published under the hub's tick lock, so `report()` may wait
   for one tick, and a tick waiting on a lock the job holds would never end
   (`tests/test_jobs.py::test_report_waits_for_a_slow_tick_and_then_completes`).

**Cancel.** A job whose work can stop cleanly is submitted with
`submit(kind, fn, cancellable=True)`; `POST /jobs/{id}/cancel` (guarded)
marks it, and its next `report()` raises `JobCancelled`, which the manager
ends as `cancelled` (not logged, not `failed`). The work translates it where
it has its own stop (the export maps it to `ExportCancelled` and removes the
subfolder it made). Work that never calls `report()` cannot be cancelled
while it runs. An export's outcome carries no path (the jobs route is
readable by any page); the full sentence is read from a loopback-only route
(`GET /exports/{id}`), as in `api/exports.py`.

On the React side, a write goes through `api/client.ts` `post` (with
`credentials: 'same-origin'`), which reads a 403's sentence; the component
disables the button that sent the request until the answer, shows the job's
progress text while it runs, and offers Reload for a 403 whose sentence asks
for it. Which control is available and why not comes from the API (for run
control, `/run/status` `controls`); the browser decides only which dialog is
open and which job it follows. Outcomes are announced in a notice region
(`aria-live` polite, assertive for a refusal or a failure).

### Exports

Plan 4c added the report export, the QC plots and the Taxonomy file to
`/v2`. The report is built by one function for both interfaces:
`ReportGenerator.generate(output_dir, *, watchlist: WatchlistInput, ...)`
(`core/export/report_generator.py`) loads no watchlist itself. Its caller
hands in `WatchlistInput.from_manager(...)` (the `/v2` job, the run-end
report, the `nanometa-report` command) or the live entries embedded in
Dash's `export-request` Store at the click (`live_watchlist_request`); a
failed load is a `load_error` that the report states (NOT SCREENED with the
reason; with active entries and no Kraken2 report read, the note says so,
and `ReportGenerator.unscreened` gives every caller the same note). Each
export writes a new subfolder (`report_folder.new_report_folder`); the
run-end report and the command pass `new_subfolder=False`. The destination
of Export Results, for `POST /exports` and Dash alike, is checked by
`core/export/destination.check_destination` (a folder named, by its full
path, a folder or one that can be made, writable, and not inside a result
folder the raw copy reads). A destination check shared by Dash's chart
exports is `export_dir_refusal` (`app/utils/export_dir.py`): inside the
results folder, and none when no results folder is open; it is applied to
the folder and to each final file path.

The React side: `frontend/src/dashboard/ExportDialog.tsx` (Export Results,
the folder dialog from `components/FolderDialog.tsx`; the export it follows
is held by `ExportFollowProvider` in the shell, and a running export the
page lost is found in `GET /exports/defaults` `running`), `qc/plotFiles.ts` and
`charts/savePng.ts` (PNG files made from the drawn SVG: computed styles in
the light scheme on white, 2x density; `prepareSvgForExport` is unit-tested,
the canvas draw is checked in Chromium), and the Taxonomy page's Export link
to `/taxonomy/export.html`. To add an export: a read-only GET route for a
file made from a view, or a guarded POST that starts a cancellable job with
its outcome free of paths; list any write in the Dash remote-refusal fence
(`tests/test_dash_refuses_remote_changes.py`); add parity rows to
`docs/parity/export.md`.

### The watchlist service

Plan 4d made one service the owner of every watchlist change
(`nanometa_live/core/watchlist/service.py`, `WatchlistService`) and kept the
watchlist across restarts in the project's state file
(`<project>/.nanometa/watchlist_state.yaml`, `core/watchlist/state_file.py`;
CLAUDE.md, "Watchlist System"). To change the watchlist from new code:

1. **Call a service operation**, never a `WatchlistManager` mutator:
   `get_watchlist_service()` and one of `set_list_enabled`,
   `set_entries_enabled`, `set_all_enabled`, `update_entry`, `add_custom`,
   `remove_custom`, `delete_list`, `adopt_imported_list`,
   `apply_verification`, `adopt_state_file`. Each takes the state it asks
   for (never a flip), names entries by their stable id
   (`state_file.stable_entry_id`, `service.entry_id_of(key)`), writes the
   state file under its lock and returns a `WatchlistOutcome` with a
   sentence; it never raises. A missing service is stated with
   `NO_SERVICE_SENTENCE`.
   `tests/test_watchlist_dash_service.py::test_only_the_service_calls_a_manager_mutator`
   fails on a mutator call outside `core/watchlist/`. Network work (a
   verification, a lookup) runs outside the service's locks and applies its
   result as one operation at the end.
2. **Read the watchlist** from the manager in the main process; elsewhere
   (a Dash worker, a command) call `ensure_manager_loaded(config)`, which
   reads the project's state file read-only. Never load it from a
   configuration's `watchlist` block: the configuration holds none
   (`tests/test_watchlist_live_readers.py::test_no_module_loads_the_watchlist_from_a_configuration`).
3. **In Dash**, a callback that changes the watchlist refuses a page from
   another computer before it calls the service (`remote_refusal`, C14), states a refusal on its
   own channel with `NOT_CHANGED_TITLE`, and writes `watchlist-tab-state`
   with `watchlist_follow.tab_state(tag)`, so the tab's renders, the entries
   snapshot and the verdict follow the change and an open tab does not
   render it twice.
4. **In the API**, a write route takes `require_write`, reads the body in the
   event loop, calls the operation in the thread pool and answers 200
   `WatchlistChanged` or 409 `WatchlistRefusal` (`api/watchlist.py`); a
   long operation is a job (`api/watchlist_jobs.py`). A route readable from
   another computer names no path (`viewmodels.watchlist.safe_problem`).
5. **Events** need nothing: the service's `on_change` wakes the hub and
   resubmits readiness, and the hub publishes `config.changed` with
   `watchlist_version` when the version moves.

### Preparation

Plan 4e put every preparation through one set of stage entry points under
one installation lock (CLAUDE.md, "Preparation"; the routes in
`docs/api-reference.md`, "Preparation"). To add or change preparation work:

1. **Run it as a stage**, through `MobileLabPreparer.run_stage` or
   `run_all` (`core/workflow/mobile_lab_preparer.py`), never a private
   `_run_*` method
   (`tests/test_preparation_dash_records.py::test_no_module_calls_a_private_stage_method`).
   A stage returns a `StageRecord` (`core/workflow/preparation_records.py`)
   whose level and sentence are decided there; a record names no path. A
   new outcome is a new function in `preparation_records.py`, not a
   sentence built at the caller.
2. **Take the lock**: in the API through `core/workflow/preparation_runs.py`
   (`run_stages`, `run_all_stages` or `locked`, holder `v2`), in Dash
   through `app/tabs/preparation_stage_runs.py` (holder `dash`; not
   re-entrant since plan 4f), on the command line with
   `preparation_lock(data_dir, "cli", what)`. A busy lock is
   `PreparationBusy`, whose `sentence` is stated at once; never wait for
   it. Write each record with `write_record(<project state>, record)` as it
   is produced, under the lock. Deletes take the lock and write no record;
   reads never take it.
3. **Write outputs complete or absent**: a genome or BLAST file goes through
   `core/utils/genome_files.py` (`place_file`, `place_copy`,
   `place_zip_member`, `blast_build_folder`, `install_blast_set`); a JSON
   file through `atomic_write_json`. Ask `cancelled()` between items, never
   inside one.
4. **Read the genome cache without building a manager**: `viewmodels/preparation_genomes.genome_cache(cache_dir)`
   for a read, `api/preparation_jobs.deleting_manager_for(config)` for a
   delete. `GenomeDownloadManager(...)` with the default `scan=True` scans
   the folder, may look names up at NCBI and runs makeblastdb; only a job
   that fetches or builds may construct one (`genome_manager_for`).
5. **Make the application follow** by calling
   `live_mappings.after_preparation(config)` in the main process at the
   end (a `/v2` job does it in its own process; a Dash worker announces
   `preparation-finished`, and `follow_finished_preparation` calls it). An
   open Dash tab follows a change written by another process through
   `app/tabs/preparation_follow.py`, keyed on the stamps of the records
   file and the genome metadata file; a new file the tab must follow is a
   new stamp there, checked with one `os.stat` per quiet tick.
6. **In the API**, a write takes `require_write`, answers within the
   request (`PreparationWrites.answer`), and long work is a job of kind
   `preparation`, `genome_download` or `genome_import` submitted with
   `cancellable=True`; the job passes `_Cancel` as `cancelled` and its
   reporter to the engine, so a cancel ends the work between items and
   never reads as a failed stage. An outcome names no path. Add a new
   write route to the lists of `tests/test_api_preparation_writes.py`
   (guard, LAN peer, 200 ms) and its fixtures to
   `scripts/dump_api_fixtures.py`.
7. **In Dash**, a changing action refuses a page from another computer
   (`remote_refusal`, C14), and its Cancel goes through a gate of
   `CANCEL_GATES` (`preparation_tab.py`), whose Store is the worker's
   `cancel=` input. A preparation worker makes at most one `set_props` call
   on any path (`::test_no_preparation_worker_calls_set_props_twice`):
   Dash keeps only the last one of a job.

The React page is `frontend/src/preparation/`; its jobs live in
`PreparationTasksProvider` in the shell, and `api/jobEnds.ts` decides which
ended job kinds make the Preparation and Watchlist pages read again
(`PAGE_CHANGING_KINDS`). A readiness row's Fix link is keyed on the check's
name as `readiness_checker.py` writes it; `tests/test_preparation_fix_links.py`
fails when a key is not such a name.

### Deployment

Plan 4f made bundle export, verify and import server jobs and removed the
Deploy Offline wizard (CLAUDE.md, "Offline Deployment"; the routes in
`docs/api-reference.md`, "Deployment"). To change bundle work:

1. **Keep the engine the one implementation**: `BundleManager.export_bundle`,
   `verify_bundle` and `import_bundle` (`core/workflow/bundle_manager.py`)
   take `progress_cb` and `cancelled`; Dash, the `/v2` jobs
   (`api/deployment_jobs.py`) and `cli/prepare.py` call them. A new check
   before an import belongs in `_verify_extracted_bundle`, so the dry run
   stays the import's.
2. **Start a child process through `bundle_children.run_child`**, never
   `subprocess.run` (AST fence:
   `tests/test_bundle_export_atomic.py::test_every_child_process_of_the_export_goes_through_run_child`).
   It starts the child in its own session and ends its process group on a
   cancel.
3. **Write the archive through `_write_archive`**: a `.partial` file, fsync,
   `os.replace`; `BundleExists` unless `replace`. Do not add a member under
   `<data_dir>/cache/run-*` (the running app's callback cache; pinned in
   `tests/test_bundle_manager.py::TestTheCallbackCacheStaysBehind`).
4. **Take the preparation lock** for an export or an import
   (`EXPORT_WHAT`, `IMPORT_WHAT`); a verify takes none. `holding()` is not
   re-entrant: a caller that holds the lock passes `lock_held=True` to
   `adopt_imported_bundle`.
5. **Adopt an import through `adopt_imported_bundle`**
   (`core/workflow/bundle_adoption.py`), in the app's process; no Dash
   module defines its own adoption
   (`tests/test_bundle_adoption.py::test_no_dash_module_defines_the_adoption`).
6. **Words come from `viewmodels/deployment_texts.py`**; an outcome names
   no path, and details with paths are read through the loopback route
   `GET /deployment/jobs/{job_id}`. A new write route goes into the lists
   of `tests/test_api_deployment_writes.py` (guard, LAN peer, 200 ms) and
   its fixtures into `scripts/dump_api_fixtures.py`.

The React page is `frontend/src/deployment/`; its jobs live in
`DeploymentTasksProvider` in the shell, and an import's end marks the
Preparation, Watchlist, Configuration and Deployment pages stale
(`api/jobEnds.ts`). The browser tests are `tests/e2e/test_v2_deployment.py`
(fake Nextflow and Kraken2; a round trip, a Cancel during a held child,
an import refused during a run, `/v2` and Dash refusing each other, a LAN
peer, axe).

### On-demand validation, Acknowledge and the star

Plan 4g (CLAUDE.md, "On-demand validation" and "API and state hub"; the routes
in `docs/api-reference.md`). To change them:

1. **One engine**: `OnDemandValidator.validate(target, config, *, held,
   cancelled, say)` (`core/workflow/on_demand_validator.py`). Dash's worker and
   the `/v2` job call it with a held validation lock. It reads results through
   `ValidationParser` and writes no figures of its own. The launch is given
   the confirmation settings the run recorded (`confirmation_settings.py`). A
   new setting that a validation task of nanometanf takes goes into
   `parameter_mapping.confirmation_params` and `CONFIRMATION_SETTING_KEYS`;
   without it the other organisms of the run are checked again with the
   pipeline's default.
2. **Take the lock, then check.** Whatever must not run beside an analysis
   takes its own lock first and asks for the other one afterwards
   (`viewmodels/on_demand.conflict_refusal`,
   `BackendManager._claim_results_folder`). The other order leaves a window in
   which both start
   (`tests/test_validation_lock.py::test_a_start_and_a_validation_at_once_never_both_launch`).
   A new file lock goes through `core/workflow/process_lock.py`.
3. **Refusals and outcomes are worded in `viewmodels/on_demand.py`**, and name
   no path.
4. **A result's taxid comes from `core/taxonomy/validation_taxids.py`** and its
   badge from `validation_levels.badge_level`. Do not compare a result's taxid
   with a watchlist entry's NCBI taxid elsewhere.
5. **Acknowledgements are written by `viewmodels/acknowledgements.acknowledge`
   only**, and what is stated of them by `ack_state` and the functions beside
   it.
6. **The star calls `viewmodels/organism_watch.set_row_watched`** in both
   interfaces.
7. **In Dash, a Store that starts a background callback has no `data` in the
   layout.** `data=None` starts the worker at every page load
   (`tests/test_no_worker_at_page_load.py`). Give its request a value that
   never repeats (`register_request_gate` does), because Dash names a job by
   its Inputs' values.
8. **A new context of the React shell goes into `SHELL_CONTEXTS`**
   (`frontend/src/catalogue/fixed.tsx`), so that no catalogue example reaches
   the live run.

The browser tests (`tests/e2e/test_v2_on_demand.py`, `test_v2_acknowledge.py`,
`test_v2_watch_star.py`) run the engine with a fake `nextflow` that publishes
files in nanometanf's layout (`tests/e2e/on_demand_rig.py`).

### Adding a configuration field

Plan 4b made the field registry the one list of Configuration fields
(`nanometa_live/viewmodels/configuration_fields.py`). A field is added in
four places, each with a fence.

1. **The registry.** Add a `FieldSpec` to `FIELDS` at its place in the
   form: `key` (the configuration key), `widget` (`<name>-input`), Dash's
   `label`, `help` and `tooltip`, `kind` (`path`, `text`, `integer`,
   `integer_or_empty`, `decimal`, `choice`, `multi`, `switch` or `source`),
   `group`, bounds (`minimum`, `maximum`, `minimum_exclusive`, `step`) or
   `choices`, and `default=_d(key)`. The default comes from
   `config_loader.default_config()`, so `create_default_config` must write
   the key (`tests/test_viewmodels_configuration.py::test_every_registry_default_is_the_configured_default`).
   A field whose state changes with the processing mode is listed in
   `MODE_STATES`; a group sentence belongs in `configuration_groups.py`.
2. **Dash.** Draw the widget in `app/components/config_form.py` with the
   helpers there (`_number_col`, `_switch_col`, `_select`, `_path_input`),
   which read the registry's words and bounds. Apply's States, the dirty
   check's Inputs and the loader's Outputs are derived from
   `CONFIG_FORM_FIELDS`; `tests/test_config_field_registry.py` fails when one
   of them differs.
3. **A grammar and a case.** The parser
   (`viewmodels/configuration_apply.parse_config_values`) reads the field by
   its kind; a refusal names it by its label. For a number field, regenerate
   `tests/fixtures/api/rules.config_numbers.json` with
   `python scripts/dump_api_fixtures.py`: the browser's check
   (`frontend/src/configuration/numbers.ts`) is held to every case of that
   file (`numbers.test.ts`, "reproduces every case of
   rules.config_numbers.json"), and `tests/test_api_fixtures.py` fails while
   the committed file differs. A new kind needs its grammar on both sides
   and cases in the file.
4. **What reads it.** Decide what reads the key (CLAUDE.md, "A control must
   do something"): the launch (`core/config/parameter_mapping.py`), a view,
   or the dashboard. The React page needs no change for a field of an
   existing kind: it renders the view's `ConfigFieldView`. Add a parity row
   to `docs/parity/configuration.md` when the field is new to an interface.

### Charts

The Quality Control page's charts (plan 3c) are plain SVG components in
`frontend/src/charts/`, drawn from numbers the API sends; the browser
computes no figure for them:

- `LineChart` (`points` of `{x, xText, y}`): a line per run of values; a
  null `y` ends the run, so a value not measured is a gap, never a zero.
- `BarChart` (`bars` of `{key, label, value}`): one bar per value; a null
  value has no bar and keeps its label and title. At most a fixed number of
  axis labels is drawn (96 bars are labelled every n-th), so the labels do
  not overlap. Since plan 3e it takes an optional `ranges` (a `{low, high}`
  or null per bar, drawn as a vertical line and listed in the hidden
  table), a labelled `reference` line, and a `tone` per bar (`neutral` or
  `caution`) that the caller sets from a field the API decided (the
  Validation chart's `identity_below_reference`); the component decides no
  threshold, and a caution bar is stated in words beside the chart, so
  colour is not the only signal.
- `Sparkline` (`values`, reference lines `refs`): the Base Quality card's
  mean quality per position with its Q20 and Q30 lines.

Plan 3f extended the two for the Validation page's coverage plots, each
option drawn from what the API sends:

- `LineChart` takes `filled` (one area per run), `marked` (x-ranges drawn
  as amber bands, each with its text in the hidden table), `xRange` (points
  outside are neither drawn nor listed), `references` (labelled horizontal
  or vertical lines), a per-point `text` for the table, and `listed`
  (false: the hidden table holds only the bands and the reference lines,
  not the points; the depth plot's 5,000 points are never listed, and
  Python says why in `table_note`).
- `BarChart` takes a vertical `marker` (`{value, label}`) in an `xDomain`
  (the histogram's first and last edge), for the depth histogram's mean.
- `ChartTable` (`table.tsx`) takes `notes`, rendered as the table's footer
  (bands, reference lines, the marker).

Each draws a visually hidden table of the numbers it shows
(`frontend/src/charts/table.tsx`), which is also what a screen reader
reads. The charts use the neutral series colour of the design tokens and
no red or green (`frontend/src/charts/charts.test.tsx`, "uses no red or
green", reads `charts.css` as well as the markup). The not-measured mark
is `NO_VALUE` (`charts/text.ts`). They have no zoom, pan or image download
(plan 3c ruling 1); the accessible table stands in for reading exact
values. The Reports page's read trend (`frontend/src/reports/ReadTrend.tsx`)
is the earlier example of the same approach.

plotly.js 3.5.0 (the version Python's plotly 6.7.0 bundles;
`tests/test_plotly_versions_agree.py`) is a dependency for figures built in
Python, the Taxonomy page's Sankey and Sunburst. `src/charts/plotly.ts` is a
partial bundle (core, Sankey, Sunburst) that `PlotlyFigure` loads with a
dynamic import, so it is one chunk shared by every page that draws a figure
and never part of the first load. Use the SVG components for lines and bars
with up to about a hundred values. `npm run size` checks the initial bundle
and each lazy route's chunks (the route chunk and everything it can load
outside the first load, identified from the chunk list the build writes to
`node_modules/.tmp/chunks.json`): QC 20 kB (9.5 kB on 2026-11-30, 10.2 kB
at the end of plan 3e, 10.7 kB on 2026-12-01), Taxonomy 425 kB (408.3 kB,
of which the plotly chunk is 399.4 kB), Validation 20 kB (10.7 kB at the end
of plan 3e, 15.8 kB after plan 3f); it fails when plotly.js is
reachable from the first load or is not exactly one chunk.

The Validation page (plan 3e) draws its match-quality chart and its three
per-read histograms with `BarChart`. The histograms are binned in Python
(30 bins over every read, with the bin labels written there), so the
browser receives at most 30 numbers per histogram and never the reads. The
match-quality chart draws the bars Python chose (`chart_keys`: at most 100,
the lowest mean identities) with a sentence on the rest, because a bar per
result was 27,488 elements at 129 organisms by 24 samples.

The Genome Coverage sub-tab (plan 3f) draws the depth plot (a filled
`LineChart` with the below-threshold stretches as bands, the threshold line
and the amplicon zoom as `xRange`), the cumulative curve (a `LineChart`)
and the depth histogram (a `BarChart` with the mean marker). Python sends
at most about 5,000 depth points, at most 50 marked stretches (closer
stretches joined, with a sentence), 50 histogram bins with their labels,
and every title, label and note; a detail response for a 5 Mbp reference is
about 77 kB. Python keeps the derived numbers per PAF version and MAPQ
filter, so a threshold change parses nothing. Dash draws the same detail
with plotly (`app/components/coverage_plots.py`) and keeps its range slider;
React has no free zoom (plan 3f ruling 2).

Which to use. A page draws with `PlotlyFigure` when Python computes the
figure's layout: the Taxonomy page's Sankey, whose node positions come from
`_calculate_hierarchical_y_positions`, and its Sunburst are built by the
same builders Dash uses and sent as plotly figure JSON without title and
annotations (`viewmodels/taxonomy.py`); the browser changes no trace, only
the backgrounds and the layout font colour, and draws the caption and
legend the view sends as text. A page draws with the SVG components when
the API sends numbers to be shown as lines or bars: the browser lays them
out, adds the hidden table of the same numbers, and loads no plotly chunk.
Re-implementing a Python layout in TypeScript, or sending plotly JSON for a
few bars, would give two definitions of one figure, or a 400 kB chunk for what the
SVG components draw without it. `PlotlyFigure` places the Sankey labels
with `placeSankeyLabels` (Dash's rule in `assets/custom.js`) after each
draw and again after plotly's 500 ms node transition, and keeps plotly's
download button with Dash's image options.

### Browser tests

`tests/e2e/` drives `/v2` in headless Chromium against a real server
(`build_asgi_app` under uvicorn on a free port, a mock backend, a generated
results tree): verdict, latency from disk to screen, shared stream, lost
connection, deep links, no external request, no content-security-policy
violation, bundled fonts, axe accessibility checks, keyboard reach, the
DOM, payload and request budgets at 96 barcodes, the Organisms page's
payload, DOM, filter-redraw and latency budgets on a tree of about 3,100
species per report (`tests/e2e/test_v2_organisms.py`), the Dashboard
remainder's DOM, payload, request and latency budgets, the Pathogen Report
from both surfaces and in print (`tests/e2e/test_v2_dashboard_remainder.py`),
and a probe report that tries external requests, the API and the page
around it, opened in a tab and embedded (`tests/e2e/test_v2_reports.py`), and
the Preparation page with fake `datasets`, `makeblastdb` and
`kraken2-inspect` executables on the path (`tests/e2e/preparation_rig.py`,
`tests/e2e/test_v2_preparation.py`: a Run All reaching the Watchlist page
and an open Dash tab, a Cancel during the genome stage, `/v2` and Dash
refusing each other, Remove All with a changed cache, a LAN peer, the
129-entry budgets and axe), and the Deployment page
(`tests/e2e/test_v2_deployment.py`: an export, verify and import round
trip, a Cancel during a held child process, `/v2` and Dash refusing each
other, a LAN peer and axe), acknowledgements, on-demand validation and the
star in both interfaces (plan 4g), and which background workers opening a
Dash page starts (`tests/e2e/test_dash_page_load.py`). They need the build, the
`e2e` extra, Chromium and `frontend/node_modules/axe-core`:

```bash
pip install -e ".[dev,e2e]"
python -m playwright install chromium
npm --prefix frontend ci --ignore-scripts && npm --prefix frontend run build
NANOMETA_E2E=1 pytest tests/e2e -o addopts=""
```

Without `NANOMETA_E2E=1` they skip. With it set they must run: a missing
Playwright or build is an error naming the remedy (`tests/e2e_gate.py`), as
is a missing Chromium or axe-core (`tests/e2e/conftest.py`), and the CI job
`e2e` fails when any test was skipped.

### Building a wheel by hand

Run the frontend build first, then `python -m build` with no flag (it writes
`dist/`). Without `--wheel` or `--sdist` the tool builds the sdist and then
builds the wheel from that sdist in a temporary directory. Do not use
`python -m build --wheel` or `pip wheel .` for a file you intend to ship:
setuptools reuses the git-ignored `build/lib` of the source tree, so after a
frontend rebuild (new content-hashed names under `assets/`) a wheel built
straight from a used checkout can carry the files of an earlier build as well.
`tests/test_wheel_ships_assets.py` builds with the recipe above (also with a
planted stale `build/lib`), and with `NANOMETA_REQUIRE_FRONTEND=1` asserts that
the wheel's `web/dist` equals the current build. The release workflow uses the
same command after `rm -rf build dist`.

### For Python-only contributors

Nothing in the Python workflow needs Node. Without a build the default
`pytest` run passes (the browser tests skip, and the wheel's frontend
checks skip unless `NANOMETA_REQUIRE_FRONTEND=1`), the Dash header shows no
link to `/v2`, `/v2` answers 404 with a page naming the build command, and
`nanometa-prepare doctor` reports the missing build as information. A change
to a response model needs steps 2 and 4 above in Python; step 3 needs Node,
and the `frontend` CI job reports it when it was left out.

## Testing

### Unit Tests

```bash
pytest tests/ -v
```

### Manual Testing

```bash
# Generate test data
python -m nanometa_live.core.testing.mock_data_generator \
    --output /tmp/test_data \
    --scenario normal

# Run with test data
python -m nanometa_live.app --main_dir /tmp/test_data --debug
```

### Import Validation

```python
# Quick check that everything imports
python -c "from nanometa_live.app.app import create_app; print('OK')"
```

## Code Style

- Follow PEP 8
- Use type hints
- Document public functions
- Keep callbacks focused and small. Extract pure decision and formatting logic
  into a sibling `app/tabs/<name>_helpers.py` module and keep only the thin
  Dash wiring (Inputs/Outputs, store reads, I/O) in the callback. The helper
  functions take plain arguments and return plain values, so they can be
  unit-tested without a running app. Every tab now follows this split; the
  helper modules are `dashboard_helpers.py` (including `select_verdict`, the
  clinical verdict state machine), `kraken2_helpers.py`, `main_tab_helpers.py`,
  `qc_tab_helpers.py`, `validation_tab_helpers.py`, `config_tab_helpers.py`,
  `preparation_helpers.py`, and `classification_helpers.py` (the Sankey and
  Sunburst figure builders).

### Formatting

```bash
# Format code
black nanometa_live/

# Sort imports
isort nanometa_live/

# Type checking
mypy nanometa_live/
```

## Debugging

### Enable Debug Mode

```bash
DASH_DEBUG=true python -m nanometa_live.app --main_dir /path/to/data
```

### Logging

```python
import logging
logging.basicConfig(level=logging.DEBUG)

# In your code
logging.debug(f"Loaded {len(df)} rows from {file_path}")
```

### Callback Debugging

Add print statements or use Dash Dev Tools in browser (debug mode).

## Performance Tips

### Caching

```python
from functools import lru_cache

@lru_cache(maxsize=10)
def expensive_calculation(param):
    return result
```

### Reduce Data Points

```python
def downsample_for_plot(df, max_points=1000):
    if len(df) <= max_points:
        return df
    step = len(df) // max_points
    return df.iloc[::step]
```

### Lazy Loading

Only load detailed data when needed:

```python
@app.callback(
    Output("detail-view", "children"),
    Input("sample-selector", "value")
)
def load_detail(sample):
    if sample == "All Samples":
        return html.Div("Select a sample for details")
    return create_detailed_view(load_detailed_data(sample))
```

## Operations

### Host binding (F10)

The Dash server binds to `127.0.0.1` (loopback only) by default.
This is intentional: it prevents accidentally exposing an
operator's running analysis to the local network. The CLI
exposes `--host` as a documented escape hatch:

```bash
# Default -- localhost only, browser must be on the same machine
python -m nanometa_live.app --port 8050

# Network-accessible -- bind on all interfaces (use behind a
# trusted firewall or SSH tunnel; the dashboard has no auth)
python -m nanometa_live.app --host 0.0.0.0 --port 8050
```

If the operator is running on a head node and wants to reach
the GUI from a workstation, prefer an SSH tunnel rather than
`--host 0.0.0.0`:

```bash
# From the workstation:
ssh -N -L 8050:localhost:8050 user@head-node
# Then browse to http://localhost:8050 on the workstation
```

The `--host` argument is defined in
`nanometa_live/app/__main__.py:46-49`.

### nanometanf nf-test runner pin (F11)

The repository ships
`nanometanf/bin/run-nf-tests.sh` which pins
`NXF_VER=25.04.7` and sets `NXF_OFFLINE=true`. Reason: Nextflow
25.10.4 does not release the watchPath DirWatcherV2 thread
after the realtime timeout sentinel fires, so any nf-test that
exercises `realtime_mode = true` hangs indefinitely once the
run logically completes (the test runner waits for the JVM to
exit before reporting success).

Use the wrapper rather than `nf-test` directly when running
realtime tests:

```bash
cd ~/Code/nanometanf
bash bin/run-nf-tests.sh test subworkflows/local/realtime_monitoring/tests/main.nf.test
```

Status (2026-05-02): the pin is still required. Track upstream
[Nextflow #26](https://github.com/nextflow-io/nextflow/issues/26)
(or the relevant follow-up) before lifting it.

### Pre-warmed conda envs (F12 / cycle 18)

`BundleManager.export_bundle(..., pre_warm_conda_envs=True)`
runs the nine pipeline scenarios listed in
`core/workflow/bundle_manager.py` to populate
`~/.nanometa/work/conda/`, which the offline-deployment bundle
then carries to the field machine. Adds about 30 minutes and
~5 GB to the build; default off so the existing flow is
unaffected. See `CLAUDE.md` "Pre-warm conda envs" for the
build-platform restriction (Linux x86_64 vs macOS arm64
cannot share envs).

## Contributing

See `CONTRIBUTING.md` for set-up and the release process, and
`docs/decisions/` for the decisions the code depends on.

1. Fork the repository
2. Create a feature branch
3. Make changes with tests
4. Run formatting and tests
5. Submit pull request

See the project's GitHub repository for the contribution workflow.
