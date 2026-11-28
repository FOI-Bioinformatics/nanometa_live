// Routes of the new interface, served under /v2. The root route carries the
// one piece of view state, the selected sample, in the search parameter
// `sample` (absent means All Samples).

import { Text } from '@mantine/core'
import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
  type RouterHistory,
} from '@tanstack/react-router'

import { DashboardPage } from './dashboard/DashboardPage'
import { AppShell } from './shell/AppShell'

export type RootSearch = { sample?: string }

/**
 * Keep `sample` only as a non-empty text; the first one when the parameter is
 * repeated (as URLSearchParams.get reads it). Anything else means All Samples.
 */
export function validateRootSearch(search: Record<string, unknown>): RootSearch {
  const raw = search.sample
  const sample = Array.isArray(raw) ? raw[0] : raw
  // The key is always returned: the router merges the validated search over
  // the raw one, so leaving it out would let a raw '' or array through.
  return { sample: typeof sample === 'string' && sample !== '' ? sample : undefined }
}

// Every search value is carried as the literal text of the URL, in both
// directions. The router's default reads values as JSON, and its query
// decoder turns a value that prints back the same as a number or a boolean
// ("12", "3.5", "true") into that number or boolean; a sample name must
// round-trip exactly, whatever it looks like. A repeated key gives an array
// of texts.
function parseSearch(searchStr: string): Record<string, string | string[]> {
  const out: Record<string, string | string[]> = {}
  for (const [key, value] of new URLSearchParams(searchStr.startsWith('?') ? searchStr.slice(1) : searchStr)) {
    const prev = out[key]
    out[key] = prev === undefined ? value : Array.isArray(prev) ? [...prev, value] : [prev, value]
  }
  return out
}

function stringifySearch(search: Record<string, unknown>): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(search)) {
    if (value === undefined) continue
    if (Array.isArray(value)) for (const v of value) params.append(key, String(v))
    else params.set(key, String(value))
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export const rootSearchOptions = { parseSearch, stringifySearch }

const rootRoute = createRootRoute({
  validateSearch: validateRootSearch,
  component: AppShell,
  notFoundComponent: () => <Text>This page is not part of the new interface.</Text>,
})

const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/',
  component: DashboardPage,
})

// The component catalogue is loaded only when opened: it adds nothing to the
// Dashboard's first load.
const catalogueRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/catalogue',
  component: lazyRouteComponent(() => import('./catalogue/CataloguePage'), 'CataloguePage'),
})

// The Organisms page is its own chunk: it adds nothing to the Dashboard's first
// load. Its own filters (ranks, min, top) are read by the page from the
// response's `filters` block, so the route keeps the raw search as it is.
const organismsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/organisms',
  component: lazyRouteComponent(() => import('./organisms/OrganismsPage'), 'OrganismsPage'),
})

const routeTree = rootRoute.addChildren([dashboardRoute, organismsRoute, catalogueRoute])

export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, basepath: '/v2', history, ...rootSearchOptions })
}

declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof createAppRouter>
  }
}
