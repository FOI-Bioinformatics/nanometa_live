import { fileURLToPath } from 'node:url'

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The build lands inside the Python package so the wheel can ship it.
// base matches the path the server mounts the files at.
export default defineConfig({
  plugins: [react()],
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
