// plotly.d.ts shares this file's name, so the "src" pattern of tsconfig
// leaves it out of the program; the reference brings it in.
// oxlint-disable-next-line typescript/triple-slash-reference
/// <reference path="./plotly.d.ts" />

// The partial plotly.js bundle: the core and the two traces the Taxonomy
// figures use, Sankey and Sunburst, and nothing else. It is loaded with a
// dynamic import by PlotlyFigure.tsx, so every page that draws a figure
// shares one chunk and the initial bundle carries none of it
// (scripts/check-bundle-size.mjs). The version is pinned to the plotly.js
// that Python's plotly bundles (tests/test_plotly_versions_agree.py).

// First, so that plotly.js finds the name `global` when it is evaluated.
import './plotlyGlobal'

import Plotly from 'plotly.js/lib/core'
import sankey from 'plotly.js/lib/sankey'
import sunburst from 'plotly.js/lib/sunburst'

Plotly.register([sankey, sunburst])

export default Plotly
