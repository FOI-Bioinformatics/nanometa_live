// The page's connection to the shared event stream, and what it invalidates.
//
// ConnectionProvider joins the stream once per page, turns each event into
// query invalidations (INVALIDATES) and reports one of three states:
//   live     events arrive (heartbeats count: the server sends one every 15 s);
//   polling  the page has no stream, and the server answered the last probe
//            of GET /api/v1/health; everything is refetched after each
//            successful probe, every POLL_INTERVAL_MS;
//   lost     the page has no stream, and the server did not answer the last
//            probe (it failed, or was still unanswered POLL_INTERVAL_MS later).
// A page has no stream when it cannot share one (no Web Locks or no
// BroadcastChannel: polling mode, probed from the start) or when it has seen
// no event for HEARTBEAT_TIMEOUT_MS. The second case covers a lock holder
// whose stream died and is not reopened, which is what a Dash tab does
// (sse_client.js). One probe is in flight at a time. A probe is abandoned
// (aborted, its result ignored) when probing stops on a stream event, at
// unmount, and on the tick that finds it still unanswered; that tick reports
// lost and sends a fresh probe at once, so a server that comes back is seen
// within one interval and no round waits on a probe of an earlier one.
// After the last event the page therefore shows live for at most
// HEARTBEAT_TIMEOUT_MS + POLL_INTERVAL_MS (45 s) while receiving nothing.
// The refetch after a successful probe does not cancel a refetch still in
// flight (cancelRefetch: false), so a slow request is not restarted every
// interval.
//
// Any stream event makes the page live and stops the probing; when events
// were missed (after a silence, or in any state other than live) it
// refetches everything once instead of the event's own keys. A tab that
// becomes visible again refetches everything.
//
// A tab that does not hold the stream sees the holder's events on the
// channel, so the same rules apply to it. When the holder closes, the next tab
// in the lock queue opens the stream and its first event is `hello`, which
// refetches everything in every tab. The same holds when the holder reopens a
// stream that ended for good (events.ts).

import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { createContext, createElement, useContext, useEffect, useState, type ReactNode } from 'react'

import { api } from './client'
import { INVALIDATES, openStream, POLL_INTERVAL_MS, streamSupported, type StreamEventType } from './events'

export const HEARTBEAT_TIMEOUT_MS = 35_000
// Defined in events.ts, which reopens a closed stream after it and cannot
// import this module (this module imports it).
export { POLL_INTERVAL_MS }

export type Connection = 'live' | 'lost' | 'polling'

const ConnectionContext = createContext<Connection | null>(null)

/** Join the stream and keep `report` told of the state; returns the cleanup. */
function watchConnection(queryClient: QueryClient, report: (state: Connection) => void,
  received: () => void): () => void {
  let missed = false                  // events may have been missed since the last one
  let current: Connection = 'live'
  let silence: ReturnType<typeof setTimeout> | undefined
  let probeTimer: ReturnType<typeof setInterval> | undefined
  let inFlight: AbortController | null = null

  const set = (next: Connection) => {
    current = next
    report(next)
  }
  const refetchAll = () => void queryClient.invalidateQueries()

  const abandonProbe = () => {
    inFlight?.abort()
    inFlight = null
  }

  const probe = () => {
    if (inFlight !== null) {
      // Unanswered for a whole interval: no answer. Abandon it and ask again.
      abandonProbe()
      set('lost')
    }
    const mine = new AbortController()
    inFlight = mine
    void api.health(mine.signal).then(() => true, () => false).then((answered) => {
      if (mine.signal.aborted) return        // abandoned: by a stream event, unmount or the next tick
      inFlight = null
      if (answered) {
        set('polling')
        void queryClient.invalidateQueries(undefined, { cancelRefetch: false })
      } else {
        set('lost')
      }
    })
  }
  const startProbing = () => {
    if (probeTimer !== undefined) return
    probe()
    probeTimer = setInterval(probe, POLL_INTERVAL_MS)
  }
  const stopProbing = () => {
    clearInterval(probeTimer)
    probeTimer = undefined
    abandonProbe()
  }

  const armSilence = () => {
    clearTimeout(silence)
    silence = setTimeout(() => {
      missed = true
      startProbing()
    }, HEARTBEAT_TIMEOUT_MS)
  }

  const onEvent = (type: StreamEventType) => {
    // An event shows what is on screen is current only when nothing was
    // missed before it; after a gap, the refetch it starts stamps the time
    // when it succeeds (the query-cache subscription in ConnectionProvider).
    if (!missed && current === 'live') received()
    stopProbing()
    if (missed || current !== 'live') {
      missed = false
      set('live')
      refetchAll()
    } else {
      const mapped = INVALIDATES[type]
      if (mapped === 'all') refetchAll()
      else for (const queryKey of mapped) void queryClient.invalidateQueries({ queryKey })
    }
    armSilence()
  }

  const stream = openStream(onEvent)
  if (stream.mode === 'shared') {
    set('live')
    armSilence()
  } else {
    set('polling')
    startProbing()
  }

  const onVisibility = () => {
    if (document.visibilityState === 'visible') refetchAll()
  }
  document.addEventListener('visibilitychange', onVisibility)

  return () => {
    document.removeEventListener('visibilitychange', onVisibility)
    clearTimeout(silence)
    stopProbing()
    stream.close()
  }
}

/** The latest time (ms) any query in the cache received data, or null. */
function latestData(queryClient: QueryClient): number | null {
  let latest: number | null = null
  for (const query of queryClient.getQueryCache().getAll()) {
    const at = query.state.dataUpdatedAt
    if (at > 0 && (latest === null || at > latest)) latest = at
  }
  return latest
}

const LastReceivedContext = createContext<number | null | undefined>(undefined)

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [connection, setConnection] = useState<Connection>(() => (streamSupported() ? 'live' : 'polling'))
  // When this tab last received data from the server: the last stream event
  // or the last successful fetch, whichever is later.
  const [lastReceived, setLastReceived] = useState<number | null>(() => latestData(queryClient))

  useEffect(() => {
    const later = (at: number) => setLastReceived((prev) => (prev === null || at > prev ? at : prev))
    const unsubscribe = queryClient.getQueryCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'success') later(event.query.state.dataUpdatedAt)
    })
    const stop = watchConnection(queryClient, setConnection, () => later(Date.now()))
    return () => {
      unsubscribe()
      stop()
    }
  }, [queryClient])

  return createElement(
    ConnectionContext.Provider,
    { value: connection },
    createElement(LastReceivedContext.Provider, { value: lastReceived }, children),
  )
}

/**
 * A connection state that does not change, for a view drawn from data already
 * in its query cache (the component catalogue): it opens no stream, takes no
 * lock and sends no probe. useConnection and useLastReceived read the values
 * given.
 */
export function FixedConnectionProvider({ connection, lastReceived, children }:
  { connection: Connection; lastReceived: number | null; children: ReactNode }) {
  return createElement(
    ConnectionContext.Provider,
    { value: connection },
    createElement(LastReceivedContext.Provider, { value: lastReceived }, children),
  )
}

/** The page's connection state; only inside a ConnectionProvider (or FixedConnectionProvider). */
export function useConnection(): Connection {
  const connection = useContext(ConnectionContext)
  if (connection === null) throw new Error('useConnection needs a ConnectionProvider above it')
  return connection
}

/**
 * When this tab last received data from the server (ms since the epoch): the
 * last stream event or successful fetch, whichever is later; null before any.
 * Only inside a ConnectionProvider (or FixedConnectionProvider).
 */
export function useLastReceived(): number | null {
  const at = useContext(LastReceivedContext)
  if (at === undefined) throw new Error('useLastReceived needs a ConnectionProvider above it')
  return at
}
