// Routes of the new interface, served under /v2. The root route carries the
// view state every page shares: the selected sample, in the search parameter
// `sample` (absent means All Samples), and the open Pathogen Report, in
// `report` (absent means none; report/opening.ts reads it).

import { Text } from '@mantine/core'
import {
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
  type RouterHistory,
} from '@tanstack/react-router'

import {
  TAXONOMY_PARAMS, type PreparationSearchText, type TaxonomySettingsText, type WatchlistSearchText,
} from './api/client'
import { DashboardPage } from './dashboard/DashboardPage'
import { AppShell } from './shell/AppShell'

export type RootSearch = { sample?: string; report?: string }

/** A parameter's first value (as URLSearchParams.get reads it) when it is a non-empty text. */
function firstText(raw: unknown): string | undefined {
  const value = Array.isArray(raw) ? raw[0] : raw
  return typeof value === 'string' && value !== '' ? value : undefined
}

/**
 * Keep `sample` and `report` only as non-empty texts; the first one when a
 * parameter is repeated. Anything else means All Samples and no report.
 */
export function validateRootSearch(search: Record<string, unknown>): RootSearch {
  // The keys are always returned: the router merges the validated search over
  // the raw one, so leaving one out would let a raw '' or array through.
  return { sample: firstText(search.sample), report: firstText(search.report) }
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

/** One setting as the URL holds it: a non-empty text, or the texts of a repeated parameter. */
function settingText(raw: unknown): string | string[] | undefined {
  if (Array.isArray(raw)) {
    const texts = raw.filter((v): v is string => typeof v === 'string')
    return texts.length === 0 ? undefined : texts.length === 1 ? texts[0] : texts
  }
  return typeof raw === 'string' && raw !== '' ? raw : undefined
}

/**
 * The Taxonomy page's eight settings as the literal text of the URL, a
 * repeated parameter as its list of texts; nothing is interpreted here. The
 * server normalises them and states the settings it applied (plan 3d, C6),
 * which the page shows.
 */
export function validateTaxonomySearch(search: Record<string, unknown>): TaxonomySettingsText {
  const out: TaxonomySettingsText = {}
  // Every key is returned, as in validateRootSearch, so that no raw value
  // the router merges over the validated search slips through.
  for (const name of TAXONOMY_PARAMS) out[name] = settingText(search[name])
  return out
}

/**
 * The Validation page's settings as the literal text of the URL: the view
 * and batch, which the server applies and states, and the card filter, the
 * card sort and the result whose reads are shown, which the page checks
 * against the choices the response offers; the sub-tab (`tab`), the Genome
 * Coverage result (`coverage`), and the confidence filter and depth threshold
 * (`min_mapq`, `depth`) applied with Apply. The first value of a repeated
 * parameter; nothing is interpreted here.
 */
export type ValidationSearch = {
  view?: string; batch?: string; status?: string; sort?: string; read?: string
  tab?: string; coverage?: string; min_mapq?: string; depth?: string; consensus?: string
}

export function validateValidationSearch(search: Record<string, unknown>): ValidationSearch {
  // Every key is returned, as in validateRootSearch.
  return {
    view: firstText(search.view),
    batch: firstText(search.batch),
    status: firstText(search.status),
    sort: firstText(search.sort),
    read: firstText(search.read),
    tab: firstText(search.tab),
    coverage: firstText(search.coverage),
    min_mapq: firstText(search.min_mapq),
    depth: firstText(search.depth),
    consensus: firstText(search.consensus),
  }
}

/**
 * The Watchlist page's search (`q`) and page (`page`) as the literal text of
 * the URL, the first value of a repeated parameter; the server normalises
 * them and states what it applied.
 */
export function validateWatchlistSearch(search: Record<string, unknown>): WatchlistSearchText {
  // Every key is returned, as in validateRootSearch.
  return { q: firstText(search.q), page: firstText(search.page) }
}

/**
 * The Preparation page's genome list (`genomes`: missing or present) and its
 * page (`genome_page`) as the literal text of the URL, the first value of a
 * repeated parameter; the server normalises them and states what it applied.
 */
export function validatePreparationSearch(search: Record<string, unknown>): PreparationSearchText {
  // Every key is returned, as in validateRootSearch.
  return { genomes: firstText(search.genomes), genome_page: firstText(search.genome_page) }
}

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

// The Reports page is its own chunk as well. It covers the whole run, so it
// reads no search parameter of its own; the root's are kept for the other pages.
const reportsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/reports',
  component: lazyRouteComponent(() => import('./reports/ReportsPage'), 'ReportsPage'),
})

// The Quality Control page is its own chunk, with the charts it draws. It
// follows the selected sample (the root's `sample`).
const qcRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/qc',
  component: lazyRouteComponent(() => import('./qc/QcPage'), 'QcPage'),
})

// The Taxonomy page is its own chunk; plotly.js is a chunk of its own again,
// loaded when the first figure is drawn. Its settings are search parameters
// of this route, kept as the URL's literal text.
const taxonomyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/taxonomy',
  validateSearch: validateTaxonomySearch,
  component: lazyRouteComponent(() => import('./taxonomy/TaxonomyPage'), 'TaxonomyPage'),
})

// The Validation page is its own chunk. Its settings (the view, the batch,
// the card filter and sort, the result whose reads are shown) are search
// parameters of this route, kept as the URL's literal text.
const validationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/validation',
  validateSearch: validateValidationSearch,
  component: lazyRouteComponent(() => import('./validation/ValidationPage'), 'ValidationPage'),
})

// The Configuration page is its own chunk. It reads no search parameter of
// its own; its unsaved edits are the page's draft, not URL state.
const configurationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/configuration',
  component: lazyRouteComponent(() => import('./configuration/ConfigurationPage'), 'ConfigurationPage'),
})

// The Watchlist page is its own chunk. Its search and page are search
// parameters of this route, kept as the URL's literal text.
const watchlistRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/watchlist',
  validateSearch: validateWatchlistSearch,
  component: lazyRouteComponent(() => import('./watchlist/WatchlistPage'), 'WatchlistPage'),
})

// The Preparation page is its own chunk. Its genome list's choice and page
// are search parameters of this route, kept as the URL's literal text.
const preparationRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/preparation',
  validateSearch: validatePreparationSearch,
  component: lazyRouteComponent(() => import('./preparation/PreparationPage'), 'PreparationPage'),
})

// The Deployment page is its own chunk.
const deploymentRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/deployment',
  component: lazyRouteComponent(() => import('./deployment/DeploymentPage'), 'DeploymentPage'),
})

const routeTree = rootRoute.addChildren([dashboardRoute, organismsRoute, taxonomyRoute, qcRoute, validationRoute,
  reportsRoute, configurationRoute, watchlistRoute, preparationRoute, deploymentRoute, catalogueRoute])

export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, basepath: '/v2', history, ...rootSearchOptions })
}

declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof createAppRouter>
  }
}
