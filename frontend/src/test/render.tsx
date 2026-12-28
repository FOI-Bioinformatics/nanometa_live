import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  type AnyRouter,
} from '@tanstack/react-router'
import { act, render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { vi } from 'vitest'

import type {
  AlertsResponse,
  ReadinessResponse,
  RunStatusResponse,
  SamplesResponse,
  VerdictResponse,
} from '../api/client'
import { ConnectionProvider } from '../api/connection'
import { keys } from '../api/queries'
import { createAppRouter, rootSearchOptions, validateRootSearch } from '../router'
import { colorSchemeManager, cssVariablesResolver, theme } from '../theme/theme'

export function renderWithProviders(ui: ReactElement) {
  return render(
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}>
      {ui}
    </MantineProvider>,
  )
}

/** Server answers to put in the query cache before the first render, by query key. */
export type Seed = Partial<{
  runStatus: RunStatusResponse
  verdict: VerdictResponse
  samples: SamplesResponse
  alerts: AlertsResponse
  readiness: ReadinessResponse
}>

/** Answers a stubbed fetch gives, by path under /api/v1 ('/verdict'); a missing path rejects. */
export type Answers = Record<string, () => Response | Promise<Response>>

export interface DataOptions {
  seed?: Seed
  /** When given, fetch is stubbed with these answers (any other path rejects). */
  answers?: Answers
  /** The URL the router starts at, under the base path: '/', '/catalogue?sample=barcode01'. */
  url?: string
}

export function testQueryClient(seed: Seed = {}): QueryClient {
  const client = new QueryClient()
  for (const [name, body] of Object.entries(seed)) {
    client.setQueryData(keys[name as keyof Seed], body)
  }
  return client
}

/** Replace fetch with one that answers the given paths and rejects every other. */
export function stubFetch(answers: Answers): ReturnType<typeof vi.fn> {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input).replace(/^\/api\/v1/, '')
    const answer = answers[path]
    if (!answer) throw new TypeError(`no answer stubbed for ${String(input)}`)
    return answer()
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function wrap(client: QueryClient, router: AnyRouter) {
  return (
    <MantineProvider
      theme={theme}
      cssVariablesResolver={cssVariablesResolver}
      colorSchemeManager={colorSchemeManager}
      defaultColorScheme="light"
      env="test"
    >
      <QueryClientProvider client={client}>
        <ConnectionProvider>
          <RouterProvider router={router} />
        </ConnectionProvider>
      </QueryClientProvider>
    </MantineProvider>
  )
}

function history(url: string) {
  return createMemoryHistory({ initialEntries: [`/v2${url === '/' ? '' : url}`] })
}

/**
 * Render one component, given these server answers, inside the providers the
 * app has (Mantine, a QueryClient, ConnectionProvider) and a router with the
 * app's root search validation and its paths. Call installStreamFakes()
 * first: ConnectionProvider joins the event stream.
 */
export async function renderWithData(ui: ReactElement, options: DataOptions = {}) {
  if (options.answers) stubFetch(options.answers)
  const client = testQueryClient(options.seed)
  const root = createRootRoute({ validateSearch: validateRootSearch, component: () => ui })
  const routeTree = root.addChildren([
    createRoute({ getParentRoute: () => root, path: '/' }),
    createRoute({ getParentRoute: () => root, path: '/organisms' }),
    createRoute({ getParentRoute: () => root, path: '/qc' }),
    createRoute({ getParentRoute: () => root, path: '/taxonomy' }),
    createRoute({ getParentRoute: () => root, path: '/reports' }),
    createRoute({ getParentRoute: () => root, path: '/validation' }),
    createRoute({ getParentRoute: () => root, path: '/preparation' }),
    createRoute({ getParentRoute: () => root, path: '/catalogue' }),
  ])
  const router = createRouter({
    routeTree,
    basepath: '/v2',
    history: history(options.url ?? '/'),
    ...rootSearchOptions,
  }) as unknown as AnyRouter
  const result = render(wrap(client, router))
  await act(async () => {
    await router.load()
  })
  return { ...result, client, router }
}

/** Render the whole application (the shell and its routes) at `url`. */
export async function renderApp(options: DataOptions = {}) {
  if (options.answers) stubFetch(options.answers)
  const client = testQueryClient(options.seed)
  const router = createAppRouter(history(options.url ?? '/')) as unknown as AnyRouter
  const result = render(wrap(client, router))
  await act(async () => {
    await router.load()
  })
  return { ...result, client, router }
}
