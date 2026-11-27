// Sums the gzip size of the JavaScript and CSS files that dist/index.html
// loads at start (not lazy chunks) and fails above the budgets.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'

const DIST = '../nanometa_live/web/dist'
const BUDGET_KB = { js: 250, css: 60 }

const html = readFileSync(join(DIST, 'index.html'), 'utf8')
const refs = [...html.matchAll(/(?:src|href)="\/v2\/([^"]+\.(js|css))"/g)]
const totals = { js: 0, css: 0 }
for (const [, path, kind] of refs) {
  totals[kind] += gzipSync(readFileSync(join(DIST, path))).length
}
const kb = (n) => n / 1000
console.log(`initial JavaScript: ${kb(totals.js).toFixed(1)} kB gzip (budget ${BUDGET_KB.js})`)
console.log(`initial CSS: ${kb(totals.css).toFixed(1)} kB gzip (budget ${BUDGET_KB.css})`)
if (refs.length === 0) {
  console.error('index.html references no script or stylesheet')
  process.exit(1)
}
if (kb(totals.js) > BUDGET_KB.js || kb(totals.css) > BUDGET_KB.css) process.exit(1)
