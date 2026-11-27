# 0013. The frontend is built at release and shipped in the wheel

**Status:** accepted (2026-11-26)

## Context

Field machines are air-gapped and install from a wheel, a conda environment
or an offline bundle; none of them has Node or network access. setuptools
package-data globs are not recursive, which once left `app/assets/fonts/`
out of the wheel while editable installs kept working.

## Decision

Frontend source lives in `frontend/`. The build output goes to
`nanometa_live/web/dist/` and is not committed. The release job builds the
frontend before the wheel and the sdist, and both contain the built files.
Vite is configured to emit one flat `assets/` directory, and both paths are
listed as package data. Fonts, icons and plotly.js are bundled; nothing is
fetched at run time, and the server sends a content security policy of
`default-src 'self'` so the browser itself refuses an external request.

## Consequences

Node is needed in CI and on the machines of people who change the frontend,
and nowhere else. A Python-only checkout without a build serves the Dash
interface and reports the missing build. The offline bundle logic needs no
change, because the interface ships inside the Python package.

## Evidence

`tests/test_wheel_ships_assets.py` inspects a built wheel for the Dash
assets and, in `TestFrontendBuild` and `TestWheelHoldsExactlyTheCurrentBuild`,
for the frontend build: both package-data globs are listed, the sdist
manifest includes the build, and with `NANOMETA_REQUIRE_FRONTEND=1` the
wheel holds exactly the files of the current build and the sdist holds every
one of them; `TestRequiredModeNeverSkips` pins that no check may skip under
that variable. Phase 2 adds the tests below to this list.

- `tests/test_frontend_serving.py`: `/v2` serves only files inside the
  build, every response carries the content security policy, the long
  cache applies only under `assets/`, and a missing build answers 404
  naming the build command.
- `tests/test_server_composition.py`: the Dash header links to `/v2` only
  when the server that runs serves it and the build is present.
- `tests/test_ci_workflows.py`: the release job builds the frontend from a
  clean build directory before the wheel and checks the wheel and the sdist
  it uploads; the default test job needs no Node; installs never run
  package scripts.
