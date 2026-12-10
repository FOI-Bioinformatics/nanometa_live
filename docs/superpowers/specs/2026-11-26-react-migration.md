# Nanometa Live: migration from Dash to React (programme spec)

Condensed on 2026-11-26 from the programme plan at
https://claude.ai/artifact/VN9SXtJSxgZRh7HFweNN2H, which is authoritative
where the two differ. The document's three diagrams (target architecture,
roadmap, application shell) and its risk, effort and testing tables are not
reproduced here. Replace this file with the document's full Markdown export
when one is taken.

## Summary

The move happens in seven phases, each ending in a release that works on its
own. Dash stays the operator's interface until the React interface has passed
a field rehearsal. Three structural changes carry most of the benefit, and all
three happen in Python: a typed API with server push, view models separated
from Dash components, and state held on the server instead of in the browser.
The first phase ships in the next release and is kept even if the migration
stops there.

## Decisions taken (2026-11-26)

| # | Decision | Outcome |
|---|----------|---------|
| 1 | Frontend maintainer | The project owner leads the frontend; Claude (Anthropic's AI assistant, through Claude Code) is the pairing developer. Recorded at Gate A on 2026-11-26, replacing the earlier plan of a collaborator leading with a team member pairing. |
| 2 | Component library and router | Mantine and TanStack Router, in a plain Vite app (create-vite, react-ts) with Mantine added by its Vite guide, managed with npm. Amended 2026-11-26 after the Phase 0 spike: Mantine's official Vite template is a Yarn 4 project that npm did not install. |
| 3 | Remote viewing | Out of scope: localhost only. |
| 4 | Releases | Phase 1 ships in 0.21.0; React becomes the default in 1.0.0. |
| 5 | Verdict placement | A compact strip on every page; the full banner with attribution on the Dashboard. |
| 6 | Mock-up reviewer | An operator from the Barcelona exercise team. |
| 7 | Targets | Accepted as working targets; re-measured on a field laptop at Gate B. |

## Goals and working targets

| Goal | Target |
|------|--------|
| Live results | 3 s or less from a report landing on disk to the screen changing, on localhost |
| Local interaction | Under 100 ms for sample, level or filter changes on loaded data, with no server round trip |
| Never frozen | Any action longer than 1 s shows progress |
| Scale | Responsive at 96 barcodes, a 129-entry watchlist and about 3,100 taxa |
| Look | One design system; WCAG 2.1 AA contrast; light and dark themes |
| Truthful | Every verdict state and failure clause is decided in Python and rendered completely |
| Air-gapped | Zero external requests, enforced by a content security policy |
| Maintainable | One schema to edit when a config or result field is added |

Not goals: multi-user hosting, a mobile-first layout, changes to `core/`
behaviour or to the nanometanf contract, and new features during the port.

## Target architecture

One Python process serves the API, the push stream, the built React files
and, until Phase 6, the Dash app. The browser holds no authoritative state.

- Browser: React pages and components (render view models only), a query
  cache (TanStack Query), charts and grids (plotly.js, AG Grid).
- Server process (FastAPI on uvicorn): REST API under `/api/v1` with typed
  models; an event stream at `/api/v1/events`; the React build as static
  files; Dash mounted through a WSGI adapter until Phase 6.
- Services in that process: the state hub (watches the results once and
  publishes changes), the job manager (threads with progress), view models
  (data, no components), the config service (one configuration, on the
  server).
- `core/` is unchanged. `select_verdict()` and attribution decide what the
  screen says.

Structural changes:

1. View models separate from components. Each callback is split into a pure
   function that returns data and a renderer. During the transition Dash
   renders from the view model and the API serialises the same object.
2. State held on the server. Configuration, watchlist state, run status and
   job status live in the server process, replacing the 77 `dcc.Store`
   components. The browser keeps only view state, in the URL.
3. Jobs in the main process. The 31 background callbacks become jobs on a
   thread pool that report progress through events.

## Technology choices

FastAPI with Pydantic models on uvicorn; Dash mounted through a2wsgi during
the transition; server-sent events for push; TypeScript (strict), React 19 and
Vite; TanStack Router and TanStack Query; Mantine; a plotly.js partial bundle
behind an in-house wrapper, with figures built in Python at first; AG Grid
Community; TanStack Virtual; types generated from the OpenAPI file; fonts and
icons bundled; Vitest and Testing Library for components; Playwright driven
from pytest for end-to-end tests; npm with a committed lock file.

## API and event contract

Versioned under `/api/v1`, described by a committed OpenAPI file, changed only
by addition within a version.

| Area | Endpoint | Phase |
|------|----------|-------|
| Run | `GET /run/status` | 1 |
| Verdict | `GET /verdict` | 1 |
| Samples | `GET /samples` | 1 |
| Events | `GET /events` | 1 |
| Verdict | `GET /alerts` | 2 |
| Run | `GET /run/readiness` | 2 |
| Organisms, taxonomy, QC, validation, reports (read) | `GET /samples/{id}/...`, `GET /validation` | 3 |
| Run control, configuration, watchlist, preparation, bundles, export, jobs | `POST`/`PUT`/`PATCH`/`DELETE` routes | 4 |

Events: `run.status`, `verdict.changed`, `results.changed`, `samples.changed`,
`readiness.changed`, `job.progress`, `job.done`, `config.changed`,
`heartbeat` (every 15 s; its absence shows a "connection lost" notice).

Rules: each response carries the freshness epoch it was computed at; events
carry increasing ids and a reconnecting browser refetches what it shows; the
server binds to localhost by default, and endpoints that change state require
a per-launch token and an origin check.

## Reactivity

1. nanometanf writes or rewrites a report.
2. The state hub's watcher sees it (the existing `check_data_freshness`, one
   server thread, every 2 s while a run is active).
3. The hub advances the epoch and recomputes run status and the verdict once.
4. The hub publishes `results.changed` and, if it moved, `verdict.changed`.
5. Open pages refetch; closed pages fetch when next opened.
6. Charts and grids update in place.

## Phases and gates

| Phase | Scope | Exit |
|-------|-------|------|
| 0. Decide and spike | Three decision records; spikes for Dash mounted in FastAPI, the event stream through that stack, and a Vite build in the wheel | Gate A: both maintainers named; each spike passes or its fallback is chosen |
| 1. API and push | API factory, state hub, run status, verdict and sample endpoints, event stream, view models for run state and the verdict banner, OpenAPI fence; Dash listens to the stream | 0.21.0. Contract tests pass; Dash and the API give identical verdicts; rig check |
| 2. Shell and dashboard | `frontend/` as a plain Vite app with Mantine added by its Vite guide (npm), design tokens, shell, router, clients, generated types; Dashboard page; alerts and readiness endpoints | Gate B: latency, bundle size and the 96-barcode drill meet their targets; operator review; estimates re-based |
| 3. Read-only data pages | Organisms, Taxonomy, Quality Control, Validation, Reports | Parity checklist per page |
| 4. Controls and forms | Job manager, config service, Start/Stop, Configuration, Watchlist, Preparation, Deployment, on-demand validation, Export | A run can be configured, started, stopped, continued and exported from `/v2` alone |
| 5. Rehearse and switch | Field rehearsal, air-gapped rig, large-watchlist drill, documentation; React at `/`, Dash at `/legacy` | 1.0.0. Gate C: rehearsal passed |
| 6. Remove Dash | Delete Dash code and seven dependencies; migrate tests | Suite passes; no unmapped test removed |

From Gate B onward no new interface work is done in Dash.

### State on 2026-12-10

Phases 0 to 4 are built. Gate A passed on 2026-11-26; Gate B passed with
conditions on 2026-11-28, which are carried to Gate C. Phase 3 was six plans (3a
to 3f, finished 2026-12-01) and Phase 4 seven (4a run control, 4b
configuration, 4c export, 4d watchlist, 4e preparation, 4f deployment, 4g
on-demand validation, Acknowledge and the star; finished 2026-12-10). Each has
a note in `docs/audit/` and a checklist in `docs/parity/`; no row of a checklist
is left out for a later plan. The Phase 4 exit, a run configured, started,
stopped, continued and exported from `/v2` alone, is covered by the browser
tests with a fake Nextflow. It has not been shown with a real pipeline run, and
the work is on a local branch that no CI run has seen.

Phase 5 takes over:

- a real run from `/v2` end to end, with an on-demand validation and a Cancel
  against real nanometanf, a real database and a real genome fetch;
- the conditions of Gate B, the first CI run of the branch, and measurements on
  a field laptop, on Linux, and in Firefox and Safari;
- a bundle of real size with containers on the air-gapped rig;
- the owner questions of the Phase 4 notes, first among them that watched
  families never reach the verdict (plan 4g's note, question 1);
- the flaky browser test
  `test_v2_configuration.py::test_a_v2_apply_reaches_a_dash_tab`.

Phase 6 removes with Dash: its background workers and their request Stores (the
`data=None` rule, requests without a value of their own), the worker that an
application has to end at its exit (`app/utils/validation_worker.py`), the
per-tab follows, the render memo that can leave a tab stale for up to 120 s, and
the Dash POST routes' weaker check. It has to keep, outside the Dash package,
the functions that `viewmodels/`, `core/` and `api/` still import from `app/`
(`tabs/dashboard_helpers.py` and `utils/outdir_resolution.py` among them).

## Packaging and offline

Source in `frontend/`; build output in `nanometa_live/web/dist/`, not
committed; the release job builds the frontend before the wheel and sdist and
both contain it; Vite emits one flat `assets/` directory; fonts, icons and
plotly.js are bundled; the server sends `default-src 'self'`; a field machine
installs without Node; new Python requirements go into `requirements.txt` and
`nanometa_live_env.yml` at the same floor.

## Invariants

Dissolve with Dash: background-callback isolation and the worker/Store/finalize
split (record 0004), the per-tick spawn ban, slim browser stores, the config
form's four lists, pattern-matching re-fire guards, the polling backstop and
debounce, the tab-gating fence, new-tab config hydration.

Carry over unchanged in Python: loader caches and the freshness epoch, verdict
selection, attribution, watchlist matching, negative controls, run-state
truthfulness, the exported report, bundles, the Nextflow launch.

Must be shown again in React: NOT SCREENED and INSUFFICIENT READS are never
green and ALL CLEAR states its depth; the verdict is aggregate-scoped; the
not-detected caveat sits above the collapsed list; caps hide cards, never
state; a sample with no output is marked, not hidden; every failure clause
reaches the screen; the DOM holds roughly the visible set; a number is
validated before Apply; every long action shows progress.
