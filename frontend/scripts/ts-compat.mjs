// openapi-typescript 7.x calls the TypeScript compiler API, which the native
// TypeScript 7 package does not provide. This hook points that one import at
// the compatibility package; the project's own type check still uses 7.
import { register } from 'node:module'

register('./ts-compat-hooks.mjs', import.meta.url)
