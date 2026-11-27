export async function resolve(specifier, context, nextResolve) {
  if (specifier === 'typescript' && context.parentURL?.includes('/node_modules/openapi-typescript/')) {
    return nextResolve('@typescript/typescript6', context)
  }
  return nextResolve(specifier, context)
}
