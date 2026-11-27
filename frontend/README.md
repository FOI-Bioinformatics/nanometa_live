# Nanometa Live web interface

React interface served at `/v2/` beside the Dash app. It reads the typed API
under `/api/v1`; it holds no authoritative state.

```
npm ci --ignore-scripts
npm run dev        # Vite dev server, proxies /api to 127.0.0.1:8050
npm run build      # writes ../nanometa_live/web/dist (ignored by git)
npm run typecheck && npm run lint && npm test
npm run size       # initial gzip budget: JavaScript 250 kB, CSS 60 kB
npm run gen:api    # regenerate src/api/schema.d.ts from docs/api/openapi-v1.json
npm run check:api  # fail when schema.d.ts differs from the committed OpenAPI file
```

openapi-typescript needs the TypeScript 5 compiler API, which TypeScript 7 lacks.
`package.json` overrides its peer to the installed TypeScript so `npm ci` resolves,
and `scripts/ts-compat-hooks.mjs` redirects its one `typescript` import to
`@typescript/typescript6` (see the comment there for scope and removal).
