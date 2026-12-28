// Why this exists: openapi-typescript 7.x builds its output with the
// TypeScript compiler API (`ts.factory`), which the native TypeScript 7
// package this project type-checks with does not provide. A nested override
// to a TypeScript 6 package fails npm's peer resolution (ERESOLVE), so the
// one import is redirected here instead.
//
// Scope: only an import of 'typescript' made from a file inside
// node_modules/openapi-typescript/ is redirected, to @typescript/typescript6.
// Nothing else in the project is affected.
//
// Remove this file, ts-compat.mjs and the NODE_OPTIONS in package.json's
// gen:api and in scripts/check-api.mjs once openapi-typescript supports
// TypeScript 7.
export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'typescript' && context.parentURL?.includes('/node_modules/openapi-typescript/')) {
    return nextResolve('@typescript/typescript6', context)
  }
  return nextResolve(specifier, context)
}
