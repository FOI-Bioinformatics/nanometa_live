# 0011. The next interface is React on a typed Python API; the verdict stays in Python

**Status:** accepted (2026-11-26)

## Context

The interface layer is about 43,300 lines in `nanometa_live/app/`, with 235
Dash callbacks of which 31 run in the background (counted from the syntax
tree on 2026-11-26). Several recorded defects
come from how Dash works rather than from the domain logic: state is held in
the browser and re-sent with each callback, updates are polled by the
client, and background work runs in spawned processes (see record 0004). An
audit on 2026-11-26 compared staying on Dash with SvelteKit, React, HTMX,
NiceGUI and Shiny for Python.

## Decision

The next major version uses a React single-page app (TypeScript, Vite,
Mantine, TanStack Router and TanStack Query) on a typed Python API (FastAPI,
Pydantic models, server-sent events). Dash stays the operator's interface
until the React interface has passed a field rehearsal. The verdict and the
per-sample attribution are decided only in Python and reach the frontend as
data; no frontend code re-implements any part of them.

## Consequences

The project takes on a second language and toolchain. The frontend is led by
the project owner, with Claude (Anthropic's AI assistant, through Claude Code)
as the pairing developer. That is one person, not the two the programme first
asked for, so the decision records, the plans and the tests carry the
knowledge a second maintainer would have held.
After the Phase 2 gate no new interface work is done in Dash; new behaviour
goes into view models and the API, which both interfaces read. The migration
runs in seven phases, each ending in a working release, and can stop after
any gate. The programme is specified in
`docs/superpowers/specs/2026-11-26-react-migration.md`.

## Evidence

`tests/test_verdict_selector.py` pins the decision logic that must remain the
single implementation. Phase 1 adds the tests below to this list.

- `tests/test_viewmodels_verdict.py`
- `tests/test_state_hub.py`
- `tests/test_api_openapi_snapshot.py`

Phase 2 adds:

- `tests/test_api_fixtures.py`: the committed response fixtures, which the
  frontend's tests and catalogue are built from, equal what the Python view
  and response models produce now.
- `tests/test_frontend_contract.py`: no verdict-state or run-state literal in
  frontend component code, and the event types and stream names of the two
  browser clients agree with the hub's.
- `tests/test_viewmodels_alerts.py` and `tests/test_api_alerts.py`: the
  alert panel is built from the hits the verdict decided on, as data, for
  Dash and the API alike.
- `tests/test_readiness_badge.py` and `tests/test_api_readiness.py`: the
  readiness badge's label is decided in Python and sent as data.
