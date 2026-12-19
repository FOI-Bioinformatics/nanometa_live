# React migration spikes (Phase 0), 2026-11-26

Three time-boxed spikes for the migration specified in
`docs/superpowers/specs/2026-11-26-react-migration.md`, run from
`docs/superpowers/plans/2026-11-26-react-migration-phase0-decide-and-spike.md`.
The spike code is on the branch `spike/react-migration`. That branch is not
merged and, when this report was written, existed only in the local
checkout; the one script later phases build on is reproduced at the end.

## Outcome

On one macOS arm64 machine, on Python 3.13 and in Chromium, the planned
arrangement worked for what was tried: the Dash app ran unchanged inside
FastAPI through a2wsgi, a server-sent event stream ran beside it, and a Vite
build installed from a wheel was served without Node.

Of 23 checks, 19 passed, 2 failed (tail latency, A6; shutdown with a stream
open at default settings, C6, which passes once a grace period is set) and 2
were not run: browsers other than Chromium (C5) and the air-gapped Linux rig
(B6).

A real pipeline run was started and stopped through the adapter (A5): two
barcodes from the Bioshield demonstration data, the database read from a USB
volume, batch mode. The run was stopped by the operator after its first
report. In a further run, Ctrl-C on the server stopped the pipeline (A7).
A run to completion was not made.

Four of the 19 passes are reduced forms of the planned check. C2 ran for 63 s
instead of ten minutes. C3 used six streams in one page instead of seven
tabs. A8 replaced `uvicorn.run` with a recorder on the spike's own server
function. B5 reused the spike environment's packages instead of resolving
dependencies. No long synchronous callback ran while a stream was open: the
export used in C2 runs in a worker process.

**Gate A passed on 2026-11-26.** The spike checks it called for are done and
the ownership question is answered: the project owner leads the frontend and
Claude, Anthropic's AI assistant working through Claude Code, is the pairing
developer. Nothing found so far selects a
fallback.

## Machines

- M1: macOS 26.2 (Darwin 25.2.0), arm64; Python 3.13.11 with Dash 4.1.0
  (from PyPI) and pydantic 2.12.5; Chromium as driven by the Playwright
  plugin (version not recorded); Node v25.7.0, npm 11.10.1. Every check that
  ran, ran here.
- No Linux machine and no x86-64 machine was used.

## Resolved versions (conda-forge, 2026-11-26)

In the `nanometa-spike` environment (Python 3.13.11; Dash 4.1.0 installed
there from PyPI): fastapi 0.165.0, starlette 1.10.0, uvicorn 0.54.0,
a2wsgi 1.10.10, pydantic 2.12.5, httpx 0.28.1.

A dry-run solve from conda-forge alone for Python 3.11 and for Python 3.12
selected dash 4.5.1, fastapi 0.165.0, starlette 1.10.0, uvicorn 0.54.0,
a2wsgi 1.10.10 and pydantic 2.14.4.

## Checks

| Check | Result | Evidence | Machine |
|-------|--------|----------|---------|
| D1 packages resolve from conda-forge with dash >= 4.0.0, no pip | PASS | `conda create --dry-run -c conda-forge --override-channels python=3.11 "dash>=4.0.0" "fastapi>=0.135.0" uvicorn a2wsgi pydantic` exits 0; same for python=3.12 | M1 |
| D2 built-in server-sent events import | PASS | `from fastapi.sse import EventSourceResponse, ServerSentEvent` exits 0 on fastapi 0.165.0 | M1 |
| D3 WSGI adapter import | PASS | `from a2wsgi import WSGIMiddleware` exits 0; signature `WSGIMiddleware(app, workers=10, send_queue_size=10)` | M1 |
| A1 all nine tabs render through the adapter | PASS | Playwright (Chromium) clicked each of the nine tabs on dataset 06; every pane rendered text; server log: 276 x 200 and 197 x 204 on `/_dash-update-component`, 0 x 500. Console held two `[LOG] Error @ dash_ag_grid/async-community.js:141` lines, which the baseline server prints as well | M1 |
| A2 a background callback completes with progress | PASS | Export Results (`generate_export`, `background=True`) finished in 2.3 s; progress label went 0% -> 60% -> 100%; `/tmp/spike-a/export/report.html` written (4.9 MB) | M1 |
| A3 Flask route and asset cache headers | PASS | `GET /reports/multiqc` 200 with a report present and 404 without; `GET /assets/styles.css` carries `cache-control: no-store, no-cache, must-revalidate, max-age=0` | M1 |
| A4 upload and download | PASS | A YAML dropped on `watchlist-upload` was imported by the background worker (file landed in `<project>/.nanometa/watchlists/`); Download-as-YAML delivered a 391-byte file naming the uploaded organism | M1 |
| A5 Start, run and Stop | PASS | Full mode through the adapter, with one event stream open in the page. Input: barcode05 and barcode06 copied from `/Volumes/sekvens2/bioshield_demo` (75 files); database `bioshield26.1_8G` read in place from that USB volume; results and work directory on the internal disk; batch mode, conda profile, nanometanf 1.12.1dev, Nextflow 26.04.6. Start: header RUNNING after 0.8 s, Stop button after 1.6 s, "Barcodes: 0 complete, 2 pending of 2" after 22 s. First Kraken2 report on disk about 5.5 min after Start (one conda environment had to be built; the database is on USB); the banner then read ACTION REQUIRED with the run's partial state. Stop: confirmation modal, header "Stopped - Run stopped (operator)" 3.5 s after the click, badge STOPPED; `.nanometa.run.json` holds `final_status: stopped`, `stop_reason: operator`; no Nextflow process and no `.nanometa.lock` afterwards. Readiness was satisfied through the app (watchlist import and Scan Database, both background callbacks), with no override | M1 |
| A6 per-tick latency within 20% of baseline | FAIL (tail only) | Scripted cycle of nine tabs x 3, three passes per server, 393-431 requests per pass, visualization mode (not an active run). Adapter: mean 5.9 / 5.2 / 6.7 ms, p50 1.5 / 1.4 / 1.4, p90 6.7 / 6.3 / 6.7, p95 45.4 / 35.2 / 47.4. Baseline: mean 5.9 / 5.1 / 5.2, p50 1.9 / 1.7 / 1.6, p90 6.9 / 6.1 / 6.4, p95 21.4 / 30.8 / 36.9. Mean, median and p90 agree; the median p95 is 45 ms against 31 ms, outside the 20% criterion, while the baseline's own p95 ranged 21-37 ms | M1 |
| A7 clean shutdown | PASS | Third real run (results and work directory on the internal disk, started through the collision modal's "Move existing & start fresh"), one browser tab attached with the shared event stream open. Before the signal: one Nextflow JVM, two task processes, `.nanometa.lock` present. SIGINT to the server: the process exited 7.1 s later; the server log shows `Shutting down Nanometa Live...`, `Stopping Nextflow pipeline...`, `Nextflow stopped by user`, `Pipeline stopped gracefully`, `Backend stopped successfully`; at 7.1 s there was no Nextflow JVM and no task process; the lock file was gone; `.nanometa.run.json` holds `final_status: stopped`, `stop_reason: operator`. Earlier probes of the same path without a pipeline: `sig_probe.py` (stand-in handler, 1.7 s idle) and `real_handler_probe.py` (real handler, one stream: 5.5 s after one SIGINT, 1.4 s after two). One SIGINT was sent in the live run | M1 |
| A8 exposure warning under uvicorn | PASS | `_run_mounted(host="0.0.0.0")` with `uvicorn.run` replaced by a recorder: the `exposure_warning` text reached stderr before the call; no public socket was opened for the check | M1 |
| C1 no buffering | PASS | `curl -N /api/v1/events` printed ids 1-5 at 0.0, 1.0, 2.0, 3.0 and 4.0 s | M1 |
| C2 stream survives Dash activity | PASS | 63 s window (not ten minutes) in Chromium: 63 events, ids contiguous, no `error` event, median gap 983 ms, largest gap 1,367 ms, across four nine-tab cycles and one background export | M1 |
| C3 connection limit observed | PASS (constraint confirmed) | With 1-5 streams open in one browser profile a request to `/api/v1/health` took 1-2 ms; with 6 open it had not answered after 4 s; after closing them, 3 ms. A sixth tab holding its own stream would stall the app in every tab | M1 |
| C4 shared connection across tabs | PASS | `sse_probe.js` loaded as a page asset in seven tabs: one tab held the lock, all seven received events, the server logged one open stream, and a request answered in 2 ms. On closing the holding tab the server logged the close (after 44 events) and one new open; the other six tabs kept receiving | M1 |
| C5 other browsers | NOT RUN | Only Chromium (Playwright) was driven. Firefox and Safari were not tested; the script opens its own stream when Web Locks or BroadcastChannel is missing | |
| C6 Ctrl-C with a stream open (added during the spike) | FAIL at defaults, PASS with a grace period | Defaults, stand-in handler, one stream (`sig_probe.py stream none`): still running 14 s after SIGINT, handler not run. Stand-in handler with a grace period: handler ran, process ended about 3 s (grace 3) and 5 s (grace 5) after the signal. Real spike server in visualization mode (which installs no handler), six tabs attached, grace 5: process exited 5.6 s after SIGINT; uvicorn logged a `CancelledError` for the stream task. Real handler in full mode: see A7 (b) | M1 |
| B1 /v2 loads with single-page fallback | PASS | `/v2`, `/v2/` and a direct load of `/v2/about` each returned the app and rendered the right page. The fallback is an explicit route that serves `index.html` for any path that is not a built file; `StaticFiles(html=True)` alone does not do this | M1 |
| B2 Mantine link through TanStack Router; type check | PASS | `createLink` around a Mantine `NavLink`; `tsc -b` exits 0; clicking the link changed the path to `/v2/about` and the page title without a reload (a marker set on `window` survived) | M1 |
| B3 content security policy, no external request | PASS | Header `default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:` on `/v2` responses; every resource entry had origin `http://localhost:8070`; no `securitypolicyviolation` event; console empty at warning level. Mantine's default font stack is the system's, so no font file is involved | M1 |
| B4 wheel contains the build | PASS | `pip wheel . --no-deps` produced `nanometa_live-0.20.0-py3-none-any.whl` (1.78 MB) listing `web/dist/index.html` and both files under `web/dist/assets/` | M1 |
| B5 serves without Node | PASS | Wheel installed into a fresh virtual environment (dependencies from the spike environment); with `PATH=/usr/bin:/bin` and no `node`, `/v2/`, `/v2/about`, both assets and the Dash root all answered 200 from `site-packages` | M1 |
| B6 air-gapped rig | NOT RUN | The rig was not rebuilt: the internal disk had 5.3 GB free. Linux, arm64 or x86-64, is therefore unshown for every check in this file | |

## C: working form

Route, as run on fastapi 0.165.0 / starlette 1.10.0 / uvicorn 0.54.0:

```python
from fastapi import FastAPI, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent

@api.get("/api/v1/events", response_class=EventSourceResponse)
async def events(request: Request):
    while not await request.is_disconnected():
        yield ServerSentEvent(data={"n": n}, event="heartbeat", id=str(n))
        await asyncio.sleep(1)
```

A dict passed as `data` is sent JSON-encoded. The route is registered before
`api.mount("/", WSGIMiddleware(dash_app.server, workers=32))`.

Server start: `uvicorn.run(api, host=..., port=..., timeout_graceful_shutdown=5)`.
Without the grace period an open stream keeps the process alive after Ctrl-C.

Browser side: `sse_probe.js` (one Web Lock holder opens the `EventSource` and
forwards on a `BroadcastChannel`). `BroadcastChannel` does not deliver to the
sending tab, so the holder calls its own handler directly.

## B: findings

- Mantine's official Vite template (`mantinedev/vite-template`, cloned
  2026-11-26) is a Yarn 4 project: `packageManager: yarn@4.18.1`, a
  `catalog:` version reference for `vite`, `vitest` and `vite-plus`, and
  `vite` resolved to `@voidzero-dev/vite-plus-core`. `npm install` refuses it
  ("Unsupported URL Type catalog:"). It also brings Storybook, oxlint,
  stylelint, knip and `react-router-dom`. The spike used `create-vite`
  (react-ts) plus Mantine installed by its Vite guide instead: 131 packages in
  the lock file, 129 MB of `node_modules`.
- Versions resolved by npm on 2026-11-26: react 19.3.1, @mantine/core 9.8.2,
  @tanstack/react-router 1.170.46, vite 8.4.0, typescript 7.0.2. Node on the
  build machine was v25.7.0, which is not an LTS line.
- Bundle for the two-route shell: JavaScript 380 kB (119 kB gzip), CSS 253 kB
  (37 kB gzip). plotly.js and AG Grid are not in it.
- Vite's default output is already one flat `assets/` directory.
- The built JavaScript contains `http://www.w3.org/...` namespace strings and
  documentation links, so a text search for external URLs in the bundle
  cannot serve as the offline check. The content security policy can.
- Dependencies were installed with `--ignore-scripts`; the build worked.
- `python -m build` fails in this checkout because a top-level `build/`
  directory shadows the module; `pip wheel . --no-deps` was used.

## Real run: observations (2026-11-26, after the first report)

- Results cannot be written to the exFAT USB volume: Nextflow's session
  cache under the results folder met `._000003` and aborted. This is the
  AppleDouble limitation already recorded in CLAUDE.md; it is unrelated to
  the adapter. A run needs its results folder on APFS.
- The app's own low-disk gate worked through the adapter: with 4.65 GiB free
  on the results volume the Start button did nothing, and the header and
  banner carried "only 4.7 GB free on the results volume" during the run.
- Background callbacks did real work through the adapter in full mode: the
  watchlist import and Scan Database (a 34 MB index of the Bioshield
  database, then "2/2 detectable at species level").
- After the operator Stop the banner read "2 pipeline tasks failed and were
  skipped" while `.nanometa.run.json` recorded `processes_failed: 0` and an
  empty `failed_tasks`. This looks like tasks ended by the Stop being
  counted as failures in the live status. It was not investigated and is
  independent of the server change.
- In the aborted second run the header still read RUNNING with "1 task
  failed (skipped)" 35 s after Start, about 25 s after Nextflow had exited;
  the run was recorded as `final_status: error` with
  `failed_tasks: ['KRAKEN2_DB_PRELOAD (db_preload)']` at 17:49:48.
- An environment variable that bypasses the readiness gate was not used.
- A shutdown by Ctrl-C is recorded with `stop_reason: operator`, the same as
  a press of Stop.
- The first attempt at A7 used the exFAT volume for results and aborted (see
  above); the passing run kept results on the internal disk after the npm
  cache was cleared at the user's instruction (7.3 GiB free).

## What the failures and findings change

| Finding | Consequence |
|---------|-------------|
| C6: with uvicorn's defaults and one stream open, a stand-in SIGINT handler had not run 14 s after the signal and the process was still alive | Phase 1 starts uvicorn with `timeout_graceful_shutdown=5` and tests for it |
| A7: with that grace period, Ctrl-C on the server during a live run stopped Nextflow and its tasks and exited in 7.1 s, with a stream open | The handler path works on uvicorn 0.54.0, which shuts down and then re-raises the signal; the uvicorn floor is therefore the tested version. One SIGINT was sent in the live run; two were tried only without a pipeline |
| A6: request time under the adapter against the current server, three passes each of about 400 requests: mean 5.2-6.7 ms against 5.1-5.9, median 1.4-1.5 against 1.6-1.9, p90 6.3-6.7 against 6.1-6.9, p95 35-47 against 21-37 | The 95th percentile was higher under the adapter in each pass, and failed the 20% criterion. Three passes of this size cannot resolve a 20% difference at the 95th percentile, since the current server's own value ranged from 21 to 37 ms. Phase 1's verification repeats the measurement during an active run with at least 5,000 requests per server |
| C3: six open streams in one browser profile stalled the next request to the app | Phase 1 must ship the shared-connection script; one stream per tab is not acceptable |
| B: Mantine's official Vite template is a Yarn 4 project that npm did not install | The programme's decision 2 ("scaffolded from Mantine's official Vite template") and its technology table ("npm with a committed lock file") cannot both hold. Either adopt Yarn 4 with the template and its Vite+ toolchain, or keep npm and build on a plain Vite app with Mantine added by its Vite guide, as the spike did. Decided on 2026-11-26, after this spike: npm with a plain Vite app, as the spike did |
| B: a text search for external URLs in the bundle finds namespace strings | A search of the build cannot serve as the offline check. The content security policy can, but it was exercised only on a two-route shell: plotly.js, AG Grid, bundled fonts and icons were not under it |
| Real run: results on the exFAT volume aborted Nextflow (`._` sidecar files) | Unrelated to the adapter, and already a recorded limitation. Any further real-run check needs its results folder on APFS with more than 5 GiB free |
| B1: the single-page fallback needs its own route | Phase 2 serves `index.html` for any `/v2` path that is not a built file |

## Not shown

- A run to completion through the adapter. Each real run was stopped, by the
  operator or by Ctrl-C, within minutes of its start.
- A second Ctrl-C during a live run, and SIGTERM during a live run.
- Anything on Linux, and anything on x86-64 (B6 and, by extension, every
  check). The D1 dependency solve was for osx-arm64 only.
- The supported Python versions at run time. Every runtime check ran on
  Python 3.13.11 with Dash 4.1.0 and pydantic 2.12.5. For Python 3.11 and
  3.12 the solver selected dash 4.5.1 and pydantic 2.14.4; that combination
  was solved, not executed.
- Firefox and Safari (C5). Only Chromium was driven; no other browser
  automation was installed, and Safari was not tried by hand.
- A stream held open for more than about one minute (C2), and a stream held
  open across a long synchronous callback.
- How long the handover in C4 takes. The new holder was in place when its
  state was first read, a few seconds after the holding tab was closed.
- An install that resolves dependencies from an index or a local channel
  (B5 reused the spike environment's packages).
- The exposure warning on the production code path (A8 used the spike's own
  server function with `uvicorn.run` replaced).
- The content security policy with charts, grids, fonts or icons in the page.
- Real-time mode.

## Gate A

| Item | State |
|------|-------|
| Frontend lead | Andreas Sjödin, the project owner (recorded 2026-11-26) |
| Pairing developer | Claude, Anthropic's AI assistant, through Claude Code (recorded 2026-11-26). The programme asked for two people so that one leaving would not strand the frontend; with one person and an AI assistant, the knowledge has to live in the decision records, the plans and the tests rather than in a second maintainer |
| Spike A, Dash mounted in FastAPI | Passed on A1-A5, A7 and A8 (A8 in reduced form); A6 failed its criterion |
| Spike C, event stream | Passed on C1-C4 (C2 and C3 in reduced form); C6 passes with a grace period; C5 not run |
| Spike B, build in the wheel | Passed on B1-B5 (B5 in reduced form); B6 not run |
| Scaffold and package manager (decision 2) | Decided 2026-11-26: npm with a plain Vite app and Mantine added by its Vite guide |

Direction: Phase 1 proceeds on FastAPI. No check selected the Flask
fallback.

## The shared-connection script

`scripts/spikes/react_migration/sse_probe.js` on the spike branch, as run in
check C4. Phase 1's `sse_client.js` is built from it.

```javascript
// Spike C: one event stream per browser, shared by every tab.
//
// HTTP/1.1 allows about six connections to one origin across all tabs, and
// an open EventSource holds one of them for as long as the tab lives. So
// exactly one tab (the holder of a Web Lock) opens the stream and forwards
// each event on a BroadcastChannel; every tab, the holder included, reads
// from the channel. When the holder closes, the lock passes to another tab,
// which opens its own stream.
//
// Throwaway code; Phase 1's sse_client.js is built from this.
(function () {
  const NAME = "nanometa-sse";
  const URL = "/api/v1/events";
  const TYPES = ["hello", "heartbeat", "run.status", "results.changed",
                 "samples.changed", "verdict.changed", "resync"];

  window.nanometaStream = function (onEvent) {
    const state = { holder: false, received: 0, lastId: null, mode: "shared" };
    const deliver = (msg) => {
      state.received += 1;
      state.lastId = msg.id;
      onEvent(msg);
    };

    const openSource = (forward) => {
      const source = new EventSource(URL);
      for (const type of TYPES) {
        source.addEventListener(type, (e) => {
          const msg = { type, id: e.lastEventId, data: e.data };
          forward(msg);
        });
      }
      return source;
    };

    if (!("locks" in navigator) || !("BroadcastChannel" in window)) {
      // No sharing available: this tab holds its own stream.
      state.mode = "own";
      state.holder = true;
      openSource(deliver);
      return state;
    }

    const channel = new BroadcastChannel(NAME);
    channel.onmessage = (e) => deliver(e.data);

    // The promise returned from the callback never resolves, so the lock is
    // held until this tab goes away; the next tab in the queue then runs.
    navigator.locks.request(NAME, () => {
      state.holder = true;
      openSource((msg) => {
        deliver(msg);              // BroadcastChannel does not echo to the sender
        channel.postMessage(msg);
      });
      return new Promise(() => {});
    });
    return state;
  };
})();
```
