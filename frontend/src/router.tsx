// Routes of the new interface, served under /v2. The root route carries the
// one piece of view state, the selected sample, in the search parameter
// `sample` (absent means All Samples).

import { Text, Title } from '@mantine/core'
import {
  createRootRoute,
  createRoute,
  createRouter,
  parseSearchWith,
  stringifySearchWith,
  type RouterHistory,
} from '@tanstack/react-router'

import { AppShell } from './shell/AppShell'

export type RootSearch = { sample?: string }

/** Keep `sample` only when it is a non-empty text; anything else means All Samples. */
export function validateRootSearch(search: Record<string, unknown>): RootSearch {
  const sample = search.sample
  return typeof sample === 'string' && sample !== '' ? { sample } : {}
}

// Search values stay text. The router's default reads each value as JSON,
// which would turn a digit-only sample name such as 007 into the number 7 and
// write it back as "007" in quotes.
export const rootSearchOptions = {
  parseSearch: parseSearchWith((value: string) => value),
  stringifySearch: stringifySearchWith((value: unknown) => String(value)),
}

const rootRoute = createRootRoute({
  validateSearch: validateRootSearch,
  component: AppShell,
  notFoundComponent: () => <Text>This page is not part of the new interface.</Text>,
})

// Placeholders: the Dashboard and the catalogue pages are added in later steps.
const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: () => <Title order={1}>Dashboard</Title>,
})

const catalogueRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/catalogue',
  component: () => <Title order={1}>Component catalogue</Title>,
})

const routeTree = rootRoute.addChildren([dashboardRoute, catalogueRoute])

export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, basepath: '/v2', history, ...rootSearchOptions })
}

declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof createAppRouter>
  }
}
