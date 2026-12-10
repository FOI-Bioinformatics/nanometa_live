// Fixed surroundings for one catalogue entry: its own query cache, filled
// before the first render, a connection state that does not change, and its
// own router on a memory history. Nothing here reaches the server: no stream,
// no lock, no probe and no request; nor the live shell the catalogue stands
// in (SHELL_CONTEXTS). A request that a component would send
// (on mount without data, or from Retry) goes to a function that either never
// answers (`pending`) or fails at once.

import {
  QueryClient,
  QueryClientProvider,
  skipToken,
  type DefaultError,
  type DefaultedQueryObserverOptions,
  type QueryKey,
  type QueryObserverOptions,
} from '@tanstack/react-query'
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  type AnyRouter,
  type ErrorComponentProps,
} from '@tanstack/react-router'
import { useEffect, useRef, useState, type Context, type ReactNode } from 'react'

import { FixedConnectionProvider, type Connection } from '../api/connection'
import { FixedNow } from '../components/serverClock'
import { AcknowledgeContext } from '../dashboard/acknowledge'
import { ExportFollowContext } from '../dashboard/exportContext'
import { DeploymentTasksContext } from '../deployment/tasksContext'
import { ValidateOpener, ValidationTasksContext } from '../organisms/validationTasks'
import { WatchContext } from '../organisms/watch'
import { PreparationTasksContext } from '../preparation/tasksContext'
import { ReportOpener } from '../report/opener'
import { RunContext } from '../run/context'
import { OfflineContext } from '../run/offline'
import { rootSearchOptions, validateRootSearch } from '../router'
import { WatchlistTasksContext } from '../watchlist/tasksContext'

/**
 * What the live shell hands to the pages below it, emptied for an example:
 * its controls act on the current run (the report dialog, with the live
 * Acknowledge in it; a start; a job), and the catalogue's page may write. A
 * control that needs one is then not drawn. catalogue.test.tsx finds every
 * context of the source and fails for one that is missing here.
 */
const SHELL_CONTEXTS = [ReportOpener, AcknowledgeContext, ExportFollowContext, RunContext, OfflineContext,
  WatchlistTasksContext, PreparationTasksContext, DeploymentTasksContext,
  ValidateOpener, ValidationTasksContext, WatchContext] as unknown as Context<null>[]

function WithoutShell({ children }: { children: ReactNode }) {
  return SHELL_CONTEXTS.reduce((inner, Shell) => <Shell.Provider value={null}>{inner}</Shell.Provider>, <>{children}</>)
}

/** The time every held answer was received: 14:32:05 local time on 27 November 2026. */
const RECEIVED_AT = new Date(2026, 10, 27, 14, 32, 5).getTime()

export interface Setup {
  /** Answers in the cache, by query key. */
  answers?: [QueryKey, unknown][]
  /** Queries whose last request failed with this error (with or without an answer held). */
  failed?: [QueryKey, Error][]
  /** Requests are never answered (the loading state); otherwise they fail at once. */
  pending?: boolean
  connection?: Connection
  /** The last contact with the server; RECEIVED_AT unless given. */
  lastContact?: number | null
  /** The entry's own URL under /v2, e.g. '/?sample=barcode99'. */
  url?: string
}

const NOT_SENT = 'The catalogue sends no request to the server'

/** A cache whose queries call no API: every query function is replaced, and nothing retries. */
class CatalogueClient extends QueryClient {
  readonly #answer: () => Promise<never>

  constructor(pending: boolean) {
    super()
    this.#answer = pending ? () => new Promise<never>(() => {}) : () => Promise.reject(new Error(NOT_SENT))
  }

  override defaultQueryOptions<TQueryFnData = unknown, TError = DefaultError, TData = TQueryFnData,
    TQueryData = TQueryFnData, TQueryKey extends QueryKey = QueryKey, TPageParam = never>(
    options: QueryObserverOptions<TQueryFnData, TError, TData, TQueryData, TQueryKey, TPageParam>
      | DefaultedQueryObserverOptions<TQueryFnData, TError, TData, TQueryData, TQueryKey>,
  ): DefaultedQueryObserverOptions<TQueryFnData, TError, TData, TQueryData, TQueryKey> {
    const defaulted = super.defaultQueryOptions(options)
    return {
      ...defaulted,
      queryFn: defaulted.queryFn === skipToken ? skipToken : this.#answer,
      retry: false,
      // A held failure stays a failure on mount; nothing refetches by itself.
      retryOnMount: false,
      refetchOnReconnect: false,
      refetchOnWindowFocus: false,
    }
  }
}

function catalogueClient(setup: Setup): QueryClient {
  const client = new CatalogueClient(setup.pending === true)
  for (const [queryKey, body] of setup.answers ?? []) client.setQueryData(queryKey, body, { updatedAt: RECEIVED_AT })
  for (const [queryKey, error] of setup.failed ?? []) {
    client.getQueryCache().build(client, { queryKey }).setState({
      status: 'error',
      error,
      errorUpdateCount: 1,
      errorUpdatedAt: RECEIVED_AT,
      fetchFailureCount: 1,
      fetchFailureReason: error,
      fetchStatus: 'idle',
    })
  }
  return client
}

function EntryError({ error }: ErrorComponentProps) {
  return <p data-entry-error role="alert">This entry failed to render: {error instanceof Error ? error.message : String(error)}</p>
}

function entryRouter(content: ReactNode, url: string): AnyRouter {
  const root = createRootRoute({ validateSearch: validateRootSearch, component: () => <>{content}</>, errorComponent: EntryError })
  const routeTree = root.addChildren([createRoute({ getParentRoute: () => root, path: '/' })])
  const history = createMemoryHistory({ initialEntries: [`/v2${url === '/' ? '' : url}`] })
  return createRouter({ routeTree, basepath: '/v2', history, ...rootSearchOptions }) as unknown as AnyRouter
}

/** Render `children` in the entry's fixed surroundings. */
export function Fixed({ setup, children }: { setup: Setup; children: ReactNode }) {
  const [client] = useState(() => catalogueClient(setup))
  const [router] = useState(() => entryRouter(children, setup.url ?? '/'))
  return (
    <QueryClientProvider client={client}>
      <FixedConnectionProvider
        connection={setup.connection ?? 'live'}
        lastContact={setup.lastContact === undefined ? RECEIVED_AT : setup.lastContact}
      >
        {/* The clock stands at the time the answers were received, so an
            example's ages are those of its fixture. */}
        <FixedNow.Provider value={RECEIVED_AT}>
          <WithoutShell><RouterProvider router={router} /></WithoutShell>
        </FixedNow.Provider>
      </FixedConnectionProvider>
    </QueryClientProvider>
  )
}

/**
 * Press, once after mounting, the first collapsed control inside: the entries
 * that exist to show an opened state. (Once: StrictMode runs an effect twice.)
 */
export function OpenOnMount({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const done = useRef(false)
  useEffect(() => {
    if (done.current) return
    done.current = true
    ref.current?.querySelector<HTMLButtonElement>('button[aria-expanded="false"]')?.click()
  }, [])
  return <div ref={ref}>{children}</div>
}
