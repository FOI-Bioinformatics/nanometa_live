# React Migration Phase 0 (Decide and Spike) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record the three decisions the migration rests on and show, by three time-boxed spikes, that the planned server and packaging arrangement works before any production code depends on it.

**Architecture:** Decision records go to `dev` through the normal route. All spike code lives on a `spike/react-migration` branch that is never merged; only the written spike report and any record amendments reach `dev`. Each spike answers a fixed list of yes/no checks, and a failed check selects a named fallback rather than reopening the design.

**Tech Stack:** Python 3.11/3.12, Dash 4, FastAPI (>= 0.135.0, built-in server-sent events), uvicorn, a2wsgi, Node LTS, Vite, React 19, Mantine, TanStack Router.

**Spec:** The programme plan "Nanometa Live: migration plan from Dash to React" (https://claude.ai/artifact/VN9SXtJSxgZRh7HFweNN2H). Task 1 saves a Markdown export of it at `docs/superpowers/specs/2026-11-26-react-migration.md` so the spec travels with the repository.

## Global Constraints

- Nothing under `nanometa_live/` changes on `dev` in this phase. Spike code is committed only to `spike/react-migration`.
- The spike branch is not merged and not rebased onto; it is kept for reference until Phase 2 ends, then deleted.
- Decided on 2026-11-26 and not reopened here: React with Mantine and TanStack Router in a Vite app scaffolded from Mantine's official Vite template; shared frontend ownership (the collaborator leads, one team member pairs); localhost only, no remote viewing; Phase 1 ships in 0.21.0; React becomes the default in 1.0.0.
- The interface must make zero external requests at run time (no CDN, no web fonts).
- A field machine installs without Node. Node is allowed only on build and development machines.
- GitHub Actions in this repository may use only actions owned by GitHub (`actions/*`) or by FOI-Bioinformatics. Anything else is installed in plain `run:` steps.
- Documentation uses modest scientific language: state what was measured and on which machine; do not generalise from one run.
- A spike check is recorded as PASS, FAIL or NOT RUN, with the command or observation that decided it. "Seems to work" is not a result.

## Review Focus

These conditions are implied by the spec and are not exercised by the checks below unless noted. Each line names where it is pinned.

1. The field laptop is Linux on x86-64; the development machine is macOS on arm64 and the air-gapped rig is Linux on arm64. A pass on those two does not show the x86-64 case. Pinned in Task 5, check B6 (the report must state the architecture of every machine a check ran on) and carried to Phase 5 as an open item.
2. An operator opens more browser tabs than HTTP/1.1 allows connections to one origin (six in Chrome). Each open event stream holds one. Pinned in Task 4, checks C3 and C4.
3. The server is started with `--host 0.0.0.0`. The existing exposure warning (`network_posture.exposure_warning`) must still be printed when uvicorn serves the app. Pinned in Task 3, check A8.
4. A long synchronous Dash callback runs while the event stream is open. The stream must keep delivering. Pinned in Task 4, check C2.
5. The operator uses a browser other than Chrome. `EventSource`, Web Locks and `BroadcastChannel` must exist there. Pinned in Task 4, check C5 (Firefox; Safari on macOS).

---

### Task 1: Decision records and the repository copy of the spec

**Files:**
- Create: `docs/superpowers/specs/2026-11-26-react-migration.md`
- Create: `docs/decisions/0011-react-frontend-on-a-typed-api.md`
- Create: `docs/decisions/0012-state-lives-on-the-server.md`
- Create: `docs/decisions/0013-frontend-is-built-at-release.md`
- Modify: `docs/decisions/README.md` (index table)
- Test: `tests/test_decision_records.py`

**Interfaces:**
- Consumes: the record format in `docs/decisions/README.md` (`# NNNN. Title`, a `**Status:**` line, then `## Context`, `## Decision`, `## Consequences`, `## Evidence`; Evidence names at least one existing file under `tests/`).
- Produces: record numbers 0011, 0012 and 0013, which the Phase 1 plan amends with its own test files.

- [ ] **Step 1: Raise the record floor in the fence test**

In `tests/test_decision_records.py`, change `test_there_are_records`:

```python
def test_there_are_records():
    assert len(_records()) >= 13
```

- [ ] **Step 2: Run it to see it fail**

Run: `pytest tests/test_decision_records.py::test_there_are_records -o addopts="" -q`
Expected: FAIL, `assert 10 >= 13`.

- [ ] **Step 3: Save the spec into the repository**

Export the programme plan as Markdown from the document's export menu and save it as `docs/superpowers/specs/2026-11-26-react-migration.md`. Add one line at the top: `Exported 2026-11-26 from https://claude.ai/artifact/VN9SXtJSxgZRh7HFweNN2H; the three diagrams are not included in the export.`

- [ ] **Step 4: Write record 0011**

`docs/decisions/0011-react-frontend-on-a-typed-api.md`, status `accepted (2026-11-26)`. Content by section:

- Context: the interface layer is about 43,300 lines with 238 callbacks, 32 of them background; several recorded defects come from Dash's model (state held in the browser and re-sent, client polling, background work in spawned processes). The SWOT audit of 2026-11-26 compared Dash, SvelteKit, React, HTMX, NiceGUI and Shiny for Python.
- Decision: the next major version uses a React single-page app (TypeScript, Vite, Mantine, TanStack Router and Query) on a typed Python API (FastAPI, Pydantic, server-sent events). Dash stays the operator's interface until the React interface has passed a field rehearsal. The verdict and attribution are decided only in Python and reach the frontend as data.
- Consequences: a second language and toolchain; shared ownership of the frontend by two named people; no new interface work in Dash after the Phase 2 gate; seven phases, each ending in a working release.
- Evidence: `tests/test_verdict_selector.py` (the decision logic that must stay the single implementation). Add a sentence that Phase 1 adds its contract tests here.

- [ ] **Step 5: Write record 0012**

`docs/decisions/0012-state-lives-on-the-server.md`, status `accepted (2026-11-26)`. Content by section:

- Context: 77 `dcc.Store` components hold state in the browser; record 0004 exists because a background worker process cannot see main-process singletons; a new browser tab hydrates from the boot-time configuration.
- Decision: run status, the active configuration, the freshness epoch, the verdict and job state are held in the server process and pushed to browsers. Long work runs as jobs in the main process. The browser keeps only view state (selected sample, filters), in the URL. This record supersedes 0004 on the day the last background callback is removed (Phase 6); until then both apply and 0004 keeps its status.
- Consequences: one results watcher instead of one poll per browser tab; a configuration shared by all tabs; DiskcacheManager, diskcache, multiprocess and dill are removed in Phase 6.
- Evidence: `tests/test_background_callback_contract.py` and `tests/test_readiness_spawn_gate.py` (the constraints this record retires).

- [ ] **Step 6: Write record 0013**

`docs/decisions/0013-frontend-is-built-at-release.md`, status `accepted (2026-11-26)`. Content by section:

- Context: field machines are air-gapped and install from a wheel, a conda environment or an offline bundle; setuptools package-data globs are not recursive, which once dropped `app/assets/fonts/` from the wheel.
- Decision: frontend source lives in `frontend/`; the build output goes to `nanometa_live/web/dist/` and is not committed; the release job builds it before the wheel and sdist, and both contain it; Vite emits one flat `assets/` directory; fonts, icons and plotly.js are bundled; the server sends a content security policy of `default-src 'self'`.
- Consequences: Node is needed in CI and on frontend contributors' machines only; a Python-only checkout without a build serves Dash and reports the missing build.
- Evidence: `tests/test_wheel_ships_assets.py` (the existing check on a built wheel, extended in Phase 2).

- [ ] **Step 7: Add the three rows to the index**

Append to the table in `docs/decisions/README.md`:

```markdown
| [0011](0011-react-frontend-on-a-typed-api.md) | The next interface is React on a typed Python API; the verdict stays in Python |
| [0012](0012-state-lives-on-the-server.md) | State lives on the server and is pushed to browsers |
| [0013](0013-frontend-is-built-at-release.md) | The frontend is built at release and shipped in the wheel |
```

- [ ] **Step 8: Run the fence**

Run: `pytest tests/test_decision_records.py -o addopts="" -q`
Expected: PASS, including the three new parametrised ids.

- [ ] **Step 9: Commit**

```bash
git add docs/superpowers/specs/2026-11-26-react-migration.md docs/decisions/ tests/test_decision_records.py
git commit -m "docs(decisions): record the React frontend, server-held state and release-time build"
```

---

### Task 2: Spike branch and dependency availability

**Files:**
- Create (spike branch): `scripts/spikes/react_migration/README.md`
- Create (spike branch): `scripts/spikes/react_migration/results.md`

**Interfaces:**
- Produces: `results.md`, a table with one row per check id (D1..D3, A1..A8, C1..C5, B1..B6), columns `Check | Result | Evidence | Machine`. Tasks 3 to 5 fill it; Task 6 turns it into the report.
- Produces: a conda environment named `nanometa-spike` and the resolved version of each new package, which become the version floors in the Phase 1 plan.

- [ ] **Step 1: Create the branch**

```bash
git switch dev && git pull --ff-only
git switch -c spike/react-migration
mkdir -p scripts/spikes/react_migration
```

- [ ] **Step 2: Build the spike environment from conda-forge only**

```bash
conda create -n nanometa-spike --clone nanometa
conda install -n nanometa-spike -c conda-forge "fastapi>=0.135.0" uvicorn a2wsgi httpx
conda list -n nanometa-spike | grep -E "^(fastapi|uvicorn|a2wsgi|pydantic|starlette|httpx|dash) "
```

Run the commands directly in a terminal with the environment activated; `conda run` swallows output on this machine.

- [ ] **Step 3: Record checks D1 to D3 in `results.md`**

- D1: all four packages resolve from conda-forge together with `dash >= 4.0.0` (PASS only if the solver succeeds without `pip`).
- D2: `python -c "from fastapi.sse import EventSourceResponse, ServerSentEvent"` exits 0.
- D3: `python -c "from a2wsgi import WSGIMiddleware"` exits 0.

Write the resolved versions beside D1. If D1 fails, record the package that blocks it; the fallback is to serve the API from a Flask blueprint in Phase 1 and move to FastAPI in Phase 6.

- [ ] **Step 4: Commit on the spike branch**

```bash
git add scripts/spikes/react_migration
git commit -m "spike: environment and dependency availability"
```

---

### Task 3: Spike A, Dash mounted inside FastAPI

**Files:**
- Create (spike branch): `scripts/spikes/react_migration/serve_mounted.py`
- Modify (spike branch): `scripts/spikes/react_migration/results.md`

**Interfaces:**
- Consumes: `nanometa_live.app.app.create_app(config, data_dir, backend_manager) -> Dash`, `nanometa_live.core.workflow.backend_manager.BackendManager(data_dir)`, `nanometa_live.app.__main__._build_visualization_config(args, data_dir, project_dir)`.
- Produces: `build(config, data_dir) -> fastapi.FastAPI` in the spike script, which Task 4 extends with the event route, and the `workers=` value for the WSGI adapter that the Phase 1 plan adopts.

- [ ] **Step 1: Write the spike server**

`serve_mounted.py` takes `--main_dir`, `--config`, `--port` (default 8070) and `--workers` (default 32). It builds the Dash app exactly as `nanometa_live.app.__main__` does, then:

```python
api = FastAPI()

@api.get("/api/v1/health")
def health():
    return {"status": "ok"}

api.mount("/", WSGIMiddleware(dash_app.server, workers=args.workers))
uvicorn.run(api, host="127.0.0.1", port=args.port, log_level="info")
```

The API route is registered before the mount, because the mount at `/` catches every other path.

- [ ] **Step 2: Start it on synthetic data and confirm the two halves answer**

```bash
python scripts/spikes/react_migration/serve_mounted.py --main_dir /tmp/nanometa_test_datasets/<a dataset> --port 8070
curl -s localhost:8070/api/v1/health
curl -s -o /dev/null -w "%{http_code}\n" localhost:8070/
```

Expected: `{"status":"ok"}` and `200`.

- [ ] **Step 3: Run checks A1 to A4 in a real browser**

Follow the `smoke-test-app` skill's tab-by-tab procedure against port 8070 and record:

- A1: all nine tabs render; no HTTP 500 on `/_dash-update-component`; console free of errors.
- A2: Export Results (a `background=True` callback with `set_progress`) runs to completion and its progress bar advances.
- A3: `GET /reports/<key>` for an existing report key returns 200, and a response under `/assets/` carries `Cache-Control: no-store`.
- A4: watchlist YAML upload (`dcc.Upload`) is accepted and Download-as-YAML (`dcc.Download`) delivers a file.

- [ ] **Step 4: Run checks A5 to A7 with a real pipeline run**

Start the spike server with the batch configuration from the demo kit (`~/nanometa-demo`) instead of `--main_dir`.

- A5: Start launches the pipeline, the header reaches Running, results appear, and Stop ends the run with `final_status: stopped` in `.nanometa.run.json`.
- A6: with the run idle for five minutes, record p50 and p95 of `/_dash-update-component` from the browser network panel; repeat under the current server (`python -m nanometa_live.app`). PASS if p95 under the adapter is within 20% of the baseline.
- A7: Ctrl-C during a run leaves no Nextflow process (`pgrep -f nextflow`) and removes `.nanometa.lock`.

- [ ] **Step 5: Run check A8**

Start with `--host 0.0.0.0` wired through to `exposure_warning(host)` as `_run_server` does today. PASS if the warning is printed to stderr before uvicorn starts.

- [ ] **Step 6: Record results and commit**

Fill rows A1 to A8 in `results.md` with the evidence (status codes, timings, file contents). If A2, A5 or A7 fails, record the fallback: the API is served from a Flask blueprint on the current server in Phase 1.

```bash
git add scripts/spikes/react_migration
git commit -m "spike A: Dash mounted in FastAPI, checks A1-A8"
```

---

### Task 4: Spike C, the event stream through the mounted stack

**Files:**
- Modify (spike branch): `scripts/spikes/react_migration/serve_mounted.py`
- Create (spike branch): `scripts/spikes/react_migration/sse_probe.js`
- Modify (spike branch): `scripts/spikes/react_migration/results.md`

**Interfaces:**
- Consumes: `build(...)` from Task 3.
- Produces: the exact route form for server-sent events (imports, decorator arguments, what is yielded) written into `results.md` under "C: working form"; the Phase 1 plan's Task 7 copies it. Produces `sse_probe.js`, the shared-connection pattern that Phase 1's `sse_client.js` is built from.

- [ ] **Step 1: Add a heartbeat stream to the spike server**

```python
from fastapi.sse import EventSourceResponse, ServerSentEvent

@api.get("/api/v1/events", response_class=EventSourceResponse)
async def events(request: Request):
    n = 0
    while not await request.is_disconnected():
        n += 1
        yield ServerSentEvent(data={"n": n}, event="heartbeat", id=str(n))
        await asyncio.sleep(1)
    logging.info("event stream closed after %d events", n)
```

If check D2 recorded a different import form, use the recorded one.

- [ ] **Step 2: Check C1, no buffering**

Run: `curl -N localhost:8070/api/v1/events`
PASS if one event arrives per second while a browser tab is open on the Dash app. Events arriving in bursts mean a layer is buffering; record which.

- [ ] **Step 3: Check C2, the stream survives Dash activity**

In the Dash page's console run `new EventSource('/api/v1/events').addEventListener('heartbeat', e => console.log(e.lastEventId))`. Leave it ten minutes, during which run Export Results once. PASS if the ids stay contiguous.

- [ ] **Step 4: Check C3, the connection limit is real**

Open seven tabs on the app, each with the `EventSource` line from Step 3. Record whether the seventh tab's Dash requests stall (expected under HTTP/1.1; this confirms the constraint and is a PASS when observed and documented).

- [ ] **Step 5: Write the shared-connection probe and check C4**

`sse_probe.js` exposes `window.nanometaStream(onEvent)`. Exactly one tab holds the `EventSource`, chosen by `navigator.locks.request('nanometa-sse', ...)`; it forwards each event on `new BroadcastChannel('nanometa-sse')`; every tab, the holder included, calls `onEvent` from the channel. When the holding tab closes, the lock passes to another tab, which opens its own `EventSource`.

Paste the file into seven tabs. PASS if all seven log events, the server log shows one open stream, and closing the holding tab moves the stream to another tab within five seconds.

- [ ] **Step 6: Check C5, other browsers**

Repeat Step 5 with two tabs in Firefox and two in Safari. Record PASS or the missing API per browser.

- [ ] **Step 7: Record the working form, results, and commit**

```bash
git add scripts/spikes/react_migration
git commit -m "spike C: event stream through the mounted stack, checks C1-C5"
```

---

### Task 5: Spike B, the frontend build inside the wheel

**Files:**
- Create (spike branch): `frontend/` (from Mantine's official Vite template)
- Modify (spike branch): `frontend/vite.config.*`, `pyproject.toml`, `.gitignore`, `scripts/spikes/react_migration/serve_mounted.py`
- Modify (spike branch): `scripts/spikes/react_migration/results.md`

**Interfaces:**
- Consumes: `[tool.setuptools.package-data]` in `pyproject.toml`; the wheel inspection pattern in `tests/test_wheel_ships_assets.py`.
- Produces: the Vite settings (`base`, `build.outDir`, flat `assets/`), the two package-data lines and the `.gitignore` line that the Phase 2 plan adopts unchanged; a measured bundle size.

- [ ] **Step 1: Scaffold from the template and add the router**

```bash
npx degit mantinedev/vite-template frontend
cd frontend && npm install && npm install @tanstack/react-router
```

Replace the template's page with two routes (`/` and `/about`) and a Mantine `NavLink` for each, rendered through TanStack Router's link (`createLink(NavLink)` or the `component` prop). This is the check that decision 2 asked for.

- [ ] **Step 2: Point the build at the Python package**

In the Vite config set `base: '/v2/'`, `build.outDir: '../nanometa_live/web/dist'`, `build.emptyOutDir: true` and `build.assetsDir: 'assets'`, with Rollup output file names that contain no further sub-directory. Run `npm run build`.

Expected: `nanometa_live/web/dist/index.html` and a single-level `nanometa_live/web/dist/assets/`.

- [ ] **Step 3: Package it**

Add to `[tool.setuptools.package-data]`:

```toml
    "web/dist/*",
    "web/dist/assets/*",
```

Add `nanometa_live/web/dist/` to `.gitignore`, then confirm that nothing else matches the new line: `git check-ignore -v frontend/src/main.tsx` must print nothing.

- [ ] **Step 4: Serve it and check B1 to B3**

In the spike server, mount `StaticFiles(directory=<package>/web/dist, html=True)` at `/v2` before the Dash mount, and add a middleware that sets `Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:` on `/v2` responses.

- B1: `/v2/` loads, both routes work, and a browser reload on `/v2/about` still renders (single-page fallback).
- B2: the Mantine `NavLink` navigates through TanStack Router without a full page load, and `npx tsc --noEmit` passes.
- B3: with the policy in place the console shows no blocked request and the network panel shows only same-origin requests; fonts and icons render.

- [ ] **Step 5: Build a wheel and check B4 and B5**

```bash
python -m build --wheel
unzip -l dist/nanometa_live-*.whl | grep -E "web/dist/(index.html|assets/)"
python -m venv /tmp/spike-venv && /tmp/spike-venv/bin/pip install dist/nanometa_live-*.whl
```

- B4: the wheel lists `nanometa_live/web/dist/index.html` and every file under `assets/`.
- B5: with Node removed from `PATH`, the installed package serves `/v2/` from the virtual environment.

Record the gzip size of the JavaScript and CSS in `assets/`.

- [ ] **Step 6: Check B6 on the air-gapped rig**

Rebuild the rig from the `offline-audit-rig` recipe, copy the wheel and a wheelhouse of its dependencies in, and install with `pip install --no-index --find-links`. PASS if `/v2/` renders with the network verified absent (loopback only, no DNS) and the console is clean. Record the operating system and CPU architecture of the rig, the build machine and any other machine a B check ran on.

- [ ] **Step 7: Record results and commit**

```bash
git add frontend pyproject.toml .gitignore scripts/spikes/react_migration
git commit -m "spike B: Vite build shipped in the wheel, checks B1-B6"
```

---

### Task 6: Spike report and Gate A

**Files:**
- Create (on `dev`): `docs/audit/react-migration-spikes-<date of completion>.md`
- Modify (on `dev`, only where a fallback was chosen): `docs/decisions/0011-*.md`, `0012-*.md`, `0013-*.md`

**Interfaces:**
- Consumes: `scripts/spikes/react_migration/results.md` from the spike branch.
- Produces: the report the Phase 1 plan reads for version floors, the WSGI adapter `workers` value, the server-sent-events route form and the shared-connection pattern.

- [ ] **Step 1: Write the report on a branch from `dev`**

```bash
git switch dev && git switch -c docs/react-migration-spike-report
```

The report contains, in this order: the machines used (operating system, CPU architecture, browser versions); the resolved package versions; the full check table copied from `results.md`; a "working forms" section with the server-sent-events route, the adapter call and the shared-connection script as they were run; every FAIL with its chosen fallback; and what was not shown (at minimum: Linux on x86-64, and a run to completion under real-time mode if that was not exercised).

- [ ] **Step 2: Amend records where a fallback was chosen**

For each FAIL that selected a fallback, add one paragraph to the affected record's Decision section naming the fallback and linking the report. Do not change a record whose checks all passed.

- [ ] **Step 3: Run the documentation fences**

Run: `pytest tests/test_decision_records.py -o addopts="" -q`
Expected: PASS.

- [ ] **Step 4: Record Gate A**

End the report with a "Gate A" section stating: the two names for shared ownership and the time each commits; PASS or FAIL per spike; and one sentence, "Phase 1 proceeds on FastAPI" or "Phase 1 proceeds on the Flask fallback". Gate A is not passed while either name is missing.

- [ ] **Step 5: Commit and push the spike branch for reference**

```bash
git add docs/audit docs/decisions
git commit -m "docs(audit): React migration spike report and Gate A"
git push -u origin spike/react-migration
```

Open a pull request for `docs/react-migration-spike-report` into `dev`. The spike branch gets no pull request.
