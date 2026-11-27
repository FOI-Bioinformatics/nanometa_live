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
// (sse_client.js). One probe is in flight at a time, and a probe result that
// arrives after a stream event or after unmount is ignored.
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
function watchConnection(queryClient: QueryClient, report: (state: Connection) => void): () => void {
  let disposed = false
  let missed = false                  // events may have been missed since the last one
  let current: Connection = 'live'
  let silence: ReturnType<typeof setTimeout> | undefined
  let probeTimer: ReturnType<typeof setInterval> | undefined
  let round = 0                       // advances whenever probing starts or stops
  let inFlightRound: number | null = null

  const set = (next: Connection) => {
    current = next
    report(next)
  }
  const refetchAll = () => void queryClient.invalidateQueries()

  const probe = () => {
    if (inFlightRound !== null) {
      // No second probe; one of this round unanswered for a whole interval counts as no answer.
      if (inFlightRound === round) set('lost')
      return
    }
    const mine = round
    inFlightRound = mine
    void api.health().then(() => true, () => false).then((answered) => {
      inFlightRound = null
      if (disposed || mine !== round) return
      if (answered) {
        set('polling')
        refetchAll()
      } else {
        set('lost')
      }
    })
  }
  const startProbing = () => {
    if (probeTimer !== undefined) return
    round++
    probe()
    probeTimer = setInterval(probe, POLL_INTERVAL_MS)
  }
  const stopProbing = () => {
    clearInterval(probeTimer)
    probeTimer = undefined
    round++
  }

  const armSilence = () => {
    clearTimeout(silence)
    silence = setTimeout(() => {
      missed = true
      startProbing()
    }, HEARTBEAT_TIMEOUT_MS)
  }

  const onEvent = (type: StreamEventType) => {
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
    disposed = true
    document.removeEventListener('visibilitychange', onVisibility)
    clearTimeout(silence)
    stopProbing()
    stream.close()
  }
}

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [connection, setConnection] = useState<Connection>(() => (streamSupported() ? 'live' : 'polling'))

  useEffect(() => watchConnection(queryClient, setConnection), [queryClient])

  return createElement(ConnectionContext.Provider, { value: connection }, children)
}

/** The page's connection state; only inside a ConnectionProvider. */
export function useConnection(): Connection {
  const connection = useContext(ConnectionContext)
  if (connection === null) throw new Error('useConnection needs a ConnectionProvider above it')
  return connection
}
