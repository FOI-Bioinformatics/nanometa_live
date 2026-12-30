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
// Timers may count only the time the machine is awake (a system sleep stops
// them), so the wall clock is also compared with the last event every
// WALL_CHECK_MS and on visibilitychange, online and pageshow: a silence
// longer than HEARTBEAT_TIMEOUT_MS by the clock starts the probing at once.
// The refetch after a successful probe does not cancel a refetch still in
// flight (cancelRefetch: false), so a slow request is not restarted every
// interval. Nor does an event's (refresh.ts): the events of one tick are
// collected for COALESCE_MS and read once, and a request in flight finishes
// and the query is then read once more. What makes the page read everything
// (hello, resync, the first event after a gap, a tab made visible) is not
// collected: it restarts the requests in flight at once. A read that is never answered is
// abandoned by the client (READ_TIMEOUT_MS).
//
// Any stream event makes the page live and stops the probing; when events
// were missed (after a silence, or in any state other than live) it
// refetches everything once instead of the event's own keys. A tab that
// becomes visible again refetches everything.
//
// The provider also records the last contact with the server: the later of
// the last stream event of any type and the last successful response of any
// kind (a query's data or an answered health probe). The connection notice
// states it; it is not the age of what is shown, which each stale mark
// states from its own query (a verdict.changed received just before the
// server died is contact, and the verdict on screen is older than it).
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
import { watchJobEnds } from './jobEnds'
import { createRefresher } from './refresh'

export const HEARTBEAT_TIMEOUT_MS = 35_000
/** How often the wall clock is compared with the time of the last event. */
export const WALL_CHECK_MS = 5_000
// Defined in events.ts, which reopens a closed stream after it and cannot
// import this module (this module imports it).
export { POLL_INTERVAL_MS }

export type Connection = 'live' | 'lost' | 'polling'

const ConnectionContext = createContext<Connection | null>(null)

/**
 * Join the stream and keep `report` told of the state; returns the cleanup.
 * `resynced` is called when an event makes the page read everything again
 * (hello, resync, or the first event after events may have been missed).
 */
function watchConnection(queryClient: QueryClient, report: (state: Connection) => void,
  contact: () => void, resynced: () => void): () => void {
  let missed = false                  // events may have been missed since the last one
  let current: Connection = 'live'
  let lastEventAt = Date.now()        // wall clock (ms) of the last event, or of the start
  let silence: ReturnType<typeof setTimeout> | undefined
  let probeTimer: ReturnType<typeof setInterval> | undefined
  let inFlight: AbortController | null = null

  const set = (next: Connection) => {
    current = next
    report(next)
  }
  const refresher = createRefresher(queryClient)
  const refetchAll = () => void queryClient.invalidateQueries()
  // job.done: the Preparation and Watchlist pages are read again only after a job that can change them.
  const jobEnded = watchJobEnds(queryClient)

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
        contact()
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

  // A silence the timers did not count (the machine slept): probe now.
  const checkWall = () => {
    if (probeTimer !== undefined || Date.now() - lastEventAt <= HEARTBEAT_TIMEOUT_MS) return
    clearTimeout(silence)
    missed = true
    startProbing()
  }

  const onEvent = (type: StreamEventType) => {
    contact()
    lastEventAt = Date.now()
    stopProbing()
    if (missed || current !== 'live') {
      missed = false
      set('live')
      refetchAll()
      resynced()
    } else {
      const mapped = INVALIDATES[type]
      if (mapped === 'all') {
        refetchAll()
        resynced()
      } else {
        refresher.refresh(mapped)
        if (type === 'job.done') void jobEnded()
      }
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
    if (document.visibilityState !== 'visible') return
    checkWall()
    refetchAll()
  }
  document.addEventListener('visibilitychange', onVisibility)
  window.addEventListener('online', checkWall)
  window.addEventListener('pageshow', checkWall)
  const wallTimer = setInterval(checkWall, WALL_CHECK_MS)

  return () => {
    document.removeEventListener('visibilitychange', onVisibility)
    window.removeEventListener('online', checkWall)
    window.removeEventListener('pageshow', checkWall)
    clearInterval(wallTimer)
    clearTimeout(silence)
    stopProbing()
    refresher.stop()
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

const LastContactContext = createContext<number | null | undefined>(undefined)

/** How many times the stream made the page read everything again (see watchConnection). */
const ResyncContext = createContext<number>(0)

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [connection, setConnection] = useState<Connection>(() => (streamSupported() ? 'live' : 'polling'))
  // The last contact with the server: the last stream event, successful
  // fetch or answered probe, whichever is later.
  const [lastContact, setLastContact] = useState<number | null>(() => latestData(queryClient))
  const [resyncs, setResyncs] = useState(0)

  useEffect(() => {
    const later = (at: number) => setLastContact((prev) => (prev === null || at > prev ? at : prev))
    const unsubscribe = queryClient.getQueryCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'success') later(event.query.state.dataUpdatedAt)
    })
    const stop = watchConnection(queryClient, setConnection, () => later(Date.now()),
      () => setResyncs((n) => n + 1))
    return () => {
      unsubscribe()
      stop()
    }
  }, [queryClient])

  return createElement(
    ConnectionContext.Provider,
    { value: connection },
    createElement(LastContactContext.Provider, { value: lastContact },
      createElement(ResyncContext.Provider, { value: resyncs }, children)),
  )
}

/**
 * A connection state that does not change, for a view drawn from data already
 * in its query cache (the component catalogue): it opens no stream, takes no
 * lock and sends no probe. useConnection and useLastContact read the values
 * given.
 */
export function FixedConnectionProvider({ connection, lastContact, children }:
  { connection: Connection; lastContact: number | null; children: ReactNode }) {
  return createElement(
    ConnectionContext.Provider,
    { value: connection },
    createElement(LastContactContext.Provider, { value: lastContact }, children),
  )
}

/** The page's connection state; only inside a ConnectionProvider (or FixedConnectionProvider). */
export function useConnection(): Connection {
  const connection = useContext(ConnectionContext)
  if (connection === null) throw new Error('useConnection needs a ConnectionProvider above it')
  return connection
}

/**
 * The last contact with the server (ms since the epoch): the last stream
 * event of any type, successful fetch or answered health probe, whichever is
 * later; null before any. Not the age of what is shown: each stale mark gives
 * its own query's time. Only inside a ConnectionProvider (or
 * FixedConnectionProvider).
 */
export function useLastContact(): number | null {
  const at = useContext(LastContactContext)
  if (at === undefined) throw new Error('useLastContact needs a ConnectionProvider above it')
  return at
}

/**
 * A count that grows each time the stream makes the page read everything
 * again (hello, resync, or events after a gap). An answer the page shows from
 * its own request (a refusal) may no longer hold after one. 0 outside a
 * ConnectionProvider's stream (FixedConnectionProvider).
 */
export function useResyncCount(): number {
  return useContext(ResyncContext)
}
