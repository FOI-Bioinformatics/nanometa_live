// plotly.js is built by its authors with `global` defined as `window`, and
// one of its dependencies (has-hover) reads `global.matchMedia` with no
// guard. This module gives the page that name before plotly.js is evaluated;
// plotly.ts imports it first. It changes nothing else.
const scope = globalThis as typeof globalThis & { global?: typeof globalThis }
scope.global ??= globalThis

export {}
