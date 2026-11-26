# React migration spikes (Phase 0), 2026-11-26

Three time-boxed spikes for the migration specified in
`docs/superpowers/specs/2026-11-26-react-migration.md`, run from
`docs/superpowers/plans/2026-11-26-react-migration-phase0-decide-and-spike.md`.
The spike code is on the branch `spike/react-migration`, which is not merged.

## Outcome

On one macOS arm64 machine, in Chromium, the planned arrangement worked: the
Dash app ran unchanged inside FastAPI through a2wsgi, a server-sent event
stream ran beside it, and a Vite build installed from a wheel was served
without Node. Seventeen of the 23 checks passed. One failed its criterion
(tail latency, A6), one failed at default settings and passed once
configured (shutdown with a stream open, C6), and four were not run: a real
pipeline Start and Stop (A5), shutdown during a real run (A7), browsers other
than Chromium (C5) and the air-gapped Linux rig (B6).

**Gate A is not passed.** It needs the two names for shared ownership, and
A5 and A7 run against a real pipeline. Nothing found so far selects a
fallback.

## Machines

- M1: macOS 26.2 (Darwin 25.2.0), arm64; Python 3.13.11; Chromium driven by
  Playwright; Node v25.7.0, npm 11.10.1. Every check that ran, ran here.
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
| A5 Start, run and Stop | NOT RUN | No real pipeline run was made: the demo kit is no longer at `~/nanometa-demo`, the Kraken2 databases are on an external volume, and the internal disk had 5.4 GB free | |
| A6 per-tick latency within 20% of baseline | FAIL (tail only) | Scripted cycle of nine tabs x 3, three passes per server, 393-431 requests per pass, visualization mode (not an active run). Adapter: mean 5.9 / 5.2 / 6.7 ms, p50 1.5 / 1.4 / 1.4, p90 6.7 / 6.3 / 6.7, p95 45.4 / 35.2 / 47.4. Baseline: mean 5.9 / 5.1 / 5.2, p50 1.9 / 1.7 / 1.6, p90 6.9 / 6.1 / 6.4, p95 21.4 / 30.8 / 36.9. Mean, median and p90 agree; the median p95 is 45 ms against 31 ms, outside the 20% criterion, while the baseline's own p95 ranged 21-37 ms | M1 |
| A7 clean shutdown | NOT RUN (mechanism probed) | Not run with a pipeline. `sig_probe.py` shows the mechanism: with no stream open, uvicorn 0.54.0 shuts down on SIGINT and then re-raises it, so the app's own handler (which calls `backend_manager.stop()`) runs, 1.7 s. See C6 for the case with a stream open | M1 |
| A8 exposure warning under uvicorn | PASS | `_run_mounted(host="0.0.0.0")` with `uvicorn.run` replaced by a recorder: the `exposure_warning` text reached stderr before the call; no public socket was opened for the check | M1 |
| C1 no buffering | PASS | `curl -N /api/v1/events` printed ids 1-5 at 0.0, 1.0, 2.0, 3.0 and 4.0 s | M1 |
| C2 stream survives Dash activity | PASS | 63 s window (not ten minutes) in Chromium: 63 events, ids contiguous, no `error` event, median gap 983 ms, largest gap 1,367 ms, across four nine-tab cycles and one background export | M1 |
| C3 connection limit observed | PASS (constraint confirmed) | With 1-5 streams open in one browser profile a request to `/api/v1/health` took 1-2 ms; with 6 open it had not answered after 4 s; after closing them, 3 ms. A sixth tab holding its own stream would stall the app in every tab | M1 |
| C4 shared connection across tabs | PASS | `sse_probe.js` loaded as a page asset in seven tabs: one tab held the lock, all seven received events, the server logged one open stream, and a request answered in 2 ms. On closing the holding tab the server logged the close (after 44 events) and one new open; the other six tabs kept receiving | M1 |
| C5 other browsers | NOT RUN | Only Chromium (Playwright) was driven. Firefox and Safari were not tested; the script opens its own stream when Web Locks or BroadcastChannel is missing | |
| C6 Ctrl-C with a stream open (added during the spike) | FAIL at defaults, PASS with a grace period | With uvicorn's defaults and one stream open, the process was still running 14 s after SIGINT and the app's own SIGINT handler had not run (`sig_probe.py stream none`). With `timeout_graceful_shutdown=5` the real spike server, six tabs attached, exited 5.6 s after SIGINT; uvicorn logged a `CancelledError` for the stream task | M1 |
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

## What the failures and findings change

| Finding | Consequence |
|---------|-------------|
| C6: with uvicorn's defaults, Ctrl-C with a stream open does not end the process, and the app's SIGINT handler, which stops the pipeline, does not run | Phase 1 starts uvicorn with `timeout_graceful_shutdown=5` and tests for it. Without this an operator who stops the server would leave Nextflow running |
| A7 mechanism: uvicorn 0.54.0 handles SIGINT itself and re-raises it after shutdown, which is what lets the app's own handler run | The behaviour is uvicorn's, so the uvicorn floor is the tested version, 0.54.0 |
| A6: mean, median and p90 request time matched the current server; the 95th percentile was higher (35-47 ms against 21-37 ms) | Not a blocker on these numbers. Phase 1's verification repeats the measurement during an active run, where the tick load is higher, and tries a different adapter worker count if the tail persists |
| C3: six open streams in one browser profile stall every further request to the app | Phase 1 must ship the shared-connection script; one stream per tab is not acceptable |
| B: Mantine's official Vite template is a Yarn 4 project that npm cannot install | Decision 2 of the programme ("scaffolded from Mantine's official Vite template", "npm with a committed lock file") cannot hold as written. Either adopt Yarn 4 with the template and its Vite+ toolchain, or keep npm and build on a plain Vite app with Mantine added by its Vite guide, as the spike did. This is the maintainers' choice and is open |
| B: a text search for external URLs in the bundle finds namespace strings | The offline guarantee rests on the content security policy, not on a search of the build |
| B1: the single-page fallback needs its own route | Phase 2 serves `index.html` for any `/v2` path that is not a built file |

## Not shown

- Start, a run to completion or Stop, and shutdown during a run, through the
  adapter (A5, A7). The databases were on an external volume and the internal
  disk had about 5 GB free.
- Anything on Linux, and anything on x86-64 (B6 and, by extension, every
  check).
- Firefox and Safari (C5).
- A stream held open for more than about one minute (C2 ran 63 s).
- An install that resolves dependencies from an index or a local channel
  (B5 reused the spike environment's packages).
- Real-time mode.

## Gate A

| Item | State |
|------|-------|
| Frontend lead (the collaborator): name and time committed | Open |
| Pairing team member: name and time committed | Open |
| Spike A, Dash mounted in FastAPI | Passed on A1-A4 and A8; A6 failed on the tail only; A5 and A7 not run |
| Spike C, event stream | Passed on C1-C4; C6 passes with a grace period; C5 not run |
| Spike B, build in the wheel | Passed on B1-B5; B6 not run |
| Scaffold and package manager (decision 2) | Open, see above |

Provisional direction: Phase 1 proceeds on FastAPI. It becomes final when A5
and A7 pass against a real pipeline run and both names are recorded here.
