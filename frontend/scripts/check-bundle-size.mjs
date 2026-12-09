// Checks the gzip size of the built interface against its budgets and fails
// above any of them, or when plotly.js could reach the first load.
//
// Initial bundle: the JavaScript and CSS files dist/index.html loads at start
// (not lazy chunks), against BUDGET_KB.
//
// Route chunks: a lazily loaded page is measured as every JavaScript chunk it
// can load, through static and dynamic imports, less the chunks of the
// initial bundle, against its budget in ROUTES. The chunks are identified by
// the source modules they hold, from the chunk list the build writes outside
// the served directory (chunkReport in vite.config.ts writes
// node_modules/.tmp/chunks.json): a page imported both by its route and by
// the catalogue shares one chunk with no single facade module, so a chunk is
// looked up by a module it contains, never by its file name.
//
// plotly.js (src/charts/plotly.ts, the partial bundle) must be one chunk of
// its own that no initial chunk holds or imports statically and that
// index.html does not reference; every figure loads it by dynamic import.
//
// Budgets (gzip, kB, 1 kB = 1000 bytes):
//   Quality Control 20: the budget set for the QC page in plan 3c.
//   Taxonomy 425: the plotly chunk measured 399.4 kB by this script on
//     2026-11-30 (plotly.js 3.5.0: core, Sankey, Sunburst; Vite reports
//     404.3 kB at its own compression level), plus 25 kB for the page's own
//     code, 424.4 kB, rounded up to the next 25 kB. Re-checked with the
//     page built on 2026-11-30: 408.5 kB for the route (the page's chunk
//     7.5 kB, PlotlyFigure 1.5 kB, a shared icon chunk, plotly 399.4 kB),
//     whose next 25 kB step is again 425, so the budget is kept.
//   Validation 20 (plan 3e ruling P1): the route measured 10.5 kB by this
//     script on 2026-11-30 with the whole BLAST part (the header, the view
//     choice, the summary, the result cards, the match-quality chart, the
//     results table and the per-read detail; the page's chunk, BarChart and
//     two shared icon chunks), plus 5 kB, 15.5 kB, rounded up to the next
//     5 kB. The provisional 15 set in Task 6 (5.1 kB measured) is replaced.
//     Plan 3f Task 6 (the Genome Coverage summary, cards and controls):
//     13.3 kB on 2026-11-30, 2.3 kB more than the 11.0 kB before it; within
//     20, so the budget is kept (the rule allows growth plus 5 kB, rounded up
//     to the next 5 kB).
//     Plan 3f Task 7 (the coverage plots and statistics, and the Consensus
//     sub-tab): 15.7 kB on 2026-11-30, 2.4 kB more than the 13.3 kB before
//     it; within 20, so the budget is kept.
//   Configuration 25 (plan 4b global constraints): the route's own budget.
//   Watchlist 20 (plan 4d, Task 10): the route's own budget.
//   Preparation 20 (plan 4e, Task 9): the route's own budget.
//   Deployment 20 (plan 4f, Task 8): the route's own budget.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'

const DIST = '../nanometa_live/web/dist'
const CHUNKS = 'node_modules/.tmp/chunks.json'
const BUDGET_KB = { js: 250, css: 60 }
const PLOTLY_MODULE = 'src/charts/plotly.ts'
const ROUTES = [
  { name: 'Quality Control', budget: 20, modules: [{ path: 'src/qc/QcPage.tsx', required: true }] },
  { name: 'Validation', budget: 20, modules: [{ path: 'src/validation/ValidationPage.tsx', required: true }] },
  { name: 'Configuration', budget: 25, modules: [{ path: 'src/configuration/ConfigurationPage.tsx', required: true }] },
  { name: 'Watchlist', budget: 20, modules: [{ path: 'src/watchlist/WatchlistPage.tsx', required: true }] },
  { name: 'Preparation', budget: 20, modules: [{ path: 'src/preparation/PreparationPage.tsx', required: true }] },
  { name: 'Deployment', budget: 20, modules: [{ path: 'src/deployment/DeploymentPage.tsx', required: true }] },
  {
    name: 'Taxonomy',
    budget: 425,
    modules: [
      { path: 'src/taxonomy/TaxonomyPage.tsx', required: true },
      { path: PLOTLY_MODULE, required: true },
    ],
  },
]

const kb = (n) => n / 1000
const gz = (path) => gzipSync(readFileSync(join(DIST, path))).length
const failures = []

// The initial bundle.
const html = readFileSync(join(DIST, 'index.html'), 'utf8')
const refs = [...html.matchAll(/(?:src|href)="\/v2\/([^"]+\.(js|css))"/g)]
const totals = { js: 0, css: 0 }
for (const [, path, kind] of refs) totals[kind] += gz(path)
console.log(`initial JavaScript: ${kb(totals.js).toFixed(1)} kB gzip (budget ${BUDGET_KB.js})`)
console.log(`initial CSS: ${kb(totals.css).toFixed(1)} kB gzip (budget ${BUDGET_KB.css})`)
if (refs.length === 0) failures.push('index.html references no script or stylesheet')
if (kb(totals.js) > BUDGET_KB.js || kb(totals.css) > BUDGET_KB.css) failures.push('the initial bundle is over its budget')

// The chunk list must describe this build: the same JavaScript files.
if (!existsSync(CHUNKS)) {
  console.error(`${CHUNKS} is missing: run npm run build`)
  process.exit(1)
}
const { chunks } = JSON.parse(readFileSync(CHUNKS, 'utf8'))
const byFile = new Map(chunks.map((c) => [c.file, c]))
const built = readdirSync(join(DIST, 'assets')).filter((f) => f.endsWith('.js')).map((f) => `assets/${f}`).sort()
if (JSON.stringify(built) !== JSON.stringify([...byFile.keys()].sort())) {
  console.error(`${CHUNKS} does not describe the build in ${DIST}: run npm run build`)
  process.exit(1)
}

/**
 * The chunks reachable from `files` through static imports, and through
 * dynamic ones too when `dynamic`. A chunk in `stop` is not followed: a page
 * imports the initial chunk, which can load every other page.
 */
function closure(files, dynamic, stop = new Set()) {
  const seen = new Set()
  const todo = [...files]
  while (todo.length) {
    const file = todo.pop()
    if (seen.has(file) || stop.has(file)) continue
    seen.add(file)
    const c = byFile.get(file)
    todo.push(...c.imports, ...(dynamic ? c.dynamicImports : []))
  }
  return seen
}

const htmlJs = refs.filter(([, , kind]) => kind === 'js').map(([, path]) => path)
const initial = closure(htmlJs, false)

// plotly.js: one chunk of its own, never in the first load.
const plotlyChunks = chunks.filter((c) => c.plotly)
const plotlyHome = chunks.filter((c) => c.modules.includes(PLOTLY_MODULE))
if (plotlyChunks.length !== 1 || plotlyHome.length !== 1 || plotlyChunks[0] !== plotlyHome[0]) {
  failures.push(`plotly.js is not one chunk of its own (${PLOTLY_MODULE}): ${plotlyChunks.map((c) => c.file).join(', ') || 'none'}`)
}
for (const c of plotlyChunks) {
  if (initial.has(c.file)) failures.push(`plotly.js is in the initial bundle: ${c.file}`)
  if (html.includes(c.file)) failures.push(`index.html references the plotly.js chunk ${c.file}`)
}

// Route chunks.
for (const route of ROUTES) {
  const roots = []
  for (const m of route.modules) {
    const home = chunks.find((c) => c.modules.includes(m.path))
    if (home) roots.push(home.file)
    else if (m.required) failures.push(`${route.name}: no chunk holds ${m.path}`)
    else console.log(`${route.name}: ${m.path} is not built yet; measured without it`)
  }
  const files = [...closure(roots, true, initial)].sort()
  const size = files.reduce((sum, f) => sum + gz(f), 0)
  console.log(`${route.name} route JavaScript: ${kb(size).toFixed(1)} kB gzip (budget ${route.budget}): ${files.join(', ')}`)
  if (roots.length && kb(size) > route.budget) failures.push(`${route.name} route is over its budget`)
}

for (const f of failures) console.error(f)
if (failures.length) process.exit(1)
