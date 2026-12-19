// Regenerates the API types into a temporary file and fails when they differ
// from the committed src/api/schema.d.ts. Needs no clean git tree.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const dir = mkdtempSync(join(tmpdir(), 'nm-api-'))
const out = join(dir, 'schema.d.ts')
try {
  execFileSync('./node_modules/.bin/openapi-typescript', ['../docs/api/openapi-v1.json', '-o', out], {
    stdio: 'inherit',
    env: { ...process.env, NODE_OPTIONS: '--import ./scripts/ts-compat.mjs' },
  })
  const fresh = readFileSync(out, 'utf8')
  const committed = readFileSync('src/api/schema.d.ts', 'utf8')
  if (fresh !== committed) {
    console.error('src/api/schema.d.ts differs from docs/api/openapi-v1.json. Run: npm run gen:api')
    process.exit(1)
  }
  console.log('src/api/schema.d.ts matches docs/api/openapi-v1.json')
} finally {
  rmSync(dir, { recursive: true, force: true })
}
