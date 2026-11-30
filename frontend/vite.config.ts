import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

const ROOT = fileURLToPath(new URL('.', import.meta.url))

/** Where the build's chunk list is written for scripts/check-bundle-size.mjs. */
const CHUNK_REPORT = fileURLToPath(new URL('./node_modules/.tmp/chunks.json', import.meta.url))

/**
 * Write each JavaScript chunk of the build with the source modules it holds,
 * what it imports, and whether it holds plotly.js. The list is written
 * outside the build directory, which is served at /v2 and packaged whole.
 */
function chunkReport(): Plugin {
  return {
    name: 'nanometa-chunk-report',
    apply: 'build',
    writeBundle(_options, bundle) {
      const chunks = Object.values(bundle).flatMap((c) => c.type !== 'chunk' ? [] : [{
        file: c.fileName,
        // The project's own modules in the chunk; a chunk shared by two
        // importers has no single facade module, so the script looks a
        // route up by the module it needs.
        modules: c.moduleIds.map((id) => relative(ROOT, id).split('\\').join('/')).filter((id) => id.startsWith('src/')),
        isEntry: c.isEntry,
        imports: c.imports,
        dynamicImports: c.dynamicImports,
        plotly: c.moduleIds.some((id) => id.includes('/node_modules/plotly.js/')),
      }])
      mkdirSync(dirname(CHUNK_REPORT), { recursive: true })
      writeFileSync(CHUNK_REPORT, `${JSON.stringify({ chunks }, null, 1)}\n`)
    },
  }
}

// The build lands inside the Python package so the wheel can ship it.
// base matches the path the server mounts the files at.
export default defineConfig({
  plugins: [react(), chunkReport()],
  base: '/v2/',
  resolve: {
    alias: { '@fixtures': fileURLToPath(new URL('../tests/fixtures/api', import.meta.url)) },
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8050' },
  },
  build: {
    outDir: '../nanometa_live/web/dist',
    emptyOutDir: true,
    // One flat directory: setuptools package-data globs are not recursive.
    assetsDir: 'assets',
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: true,
  },
})
