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
assets; Phase 2 extends it to the frontend build.
