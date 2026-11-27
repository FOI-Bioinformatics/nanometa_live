# 0012. State lives on the server and is pushed to browsers

**Status:** accepted (2026-11-26)

## Context

The Dash interface keeps its state in 77 `dcc.Store` components in the
browser. Record 0004 exists because a background worker process cannot see
main-process singletons, and a browser tab opened mid-run starts from the
boot-time configuration rather than the live one. Each open tab polls and
recomputes on its own.

## Decision

Run status, the active configuration, the freshness epoch, the verdict and
job state are held in the server process and pushed to browsers over one
event stream. Long work runs as jobs in the main process, where the
singletons are live. The browser keeps only view state (the selected sample,
filters), in the URL. This record supersedes 0004 on the day the last
background callback is removed (Phase 6); until then both apply and 0004
keeps its status.

## Consequences

One watcher reads the results directory for all browsers instead of one poll
per tab. Every tab shows the same configuration. During the transition the
server keeps a copy of the configuration that Dash sends it, and two tabs
holding different configurations overwrite each other's copy until the
config service of Phase 4 becomes the authority. DiskcacheManager, diskcache,
multiprocess and dill are removed in Phase 6.

## Evidence

`tests/test_background_callback_contract.py` and
`tests/test_readiness_spawn_gate.py` pin the constraints this record
retires. Phase 1 adds the tests below to this list.

- `tests/test_viewmodels_verdict.py`
- `tests/test_state_hub.py`
- `tests/test_api_openapi_snapshot.py`

Phase 2 adds:

- `tests/test_readiness_service.py`: one readiness service per process holds
  the result that Dash and the API read; the hub never runs a check; a
  worker's result is adopted only under the fingerprint it checked.
