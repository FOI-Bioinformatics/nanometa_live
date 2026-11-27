// The page's connection to the shared event stream, and what it invalidates.
//
// ConnectionProvider joins the stream once per page and turns each event into
// query invalidations (INVALIDATES). It reports
//   live     events arrive (heartbeats count: they come every 15 s),
//   lost     no event of any type for HEARTBEAT_TIMEOUT_MS; the next event
//            makes it live again and refetches everything, since events were
//            missed in between,
//   polling  this page cannot share a stream (no Web Locks or no
//            BroadcastChannel); no stream is opened, the queries refetch every
//            POLL_INTERVAL_MS, and the page is never reported lost.
// A tab that becomes visible again refetches everything.
//
// A tab that does not hold the stream sees the holder's events on the channel,
// so the same silence rule applies to it. When the holder closes, the next tab
// in the lock queue opens the stream and its first event is `hello`, which
// refetches everything in every tab; a gap longer than the limit shows as
// lost until that `hello` arrives. The same holds when the holder reopens a
// stream that ended for good (events.ts).

import { useQueryClient } from '@tanstack/react-query'
import { createContext, createElement, useContext, useEffect, useState, type ReactNode } from 'react'

import { INVALIDATES, openStream, POLL_INTERVAL_MS, streamSupported, type StreamEventType } from './events'

export const HEARTBEAT_TIMEOUT_MS = 35_000
// Defined in events.ts, which reopens a closed stream after it and cannot
// import this module (this module imports it).
export { POLL_INTERVAL_MS }

export type Connection = 'live' | 'lost' | 'polling'

const ConnectionContext = createContext<Connection | null>(null)

export function ConnectionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [connection, setConnection] = useState<Connection>(() => (streamSupported() ? 'live' : 'polling'))

  useEffect(() => {
    const refetchAll = () => void queryClient.invalidateQueries()
    let lost = false
    let silence: ReturnType<typeof setTimeout> | undefined

    const armSilence = () => {
      clearTimeout(silence)
      silence = setTimeout(() => {
        lost = true
        setConnection('lost')
      }, HEARTBEAT_TIMEOUT_MS)
    }

    const onEvent = (type: StreamEventType) => {
      if (lost) {
        lost = false
        setConnection('live')
        refetchAll()
      } else {
        const mapped = INVALIDATES[type]
        if (mapped === 'all') refetchAll()
        else for (const queryKey of mapped) void queryClient.invalidateQueries({ queryKey })
      }
      armSilence()
    }

    const stream = openStream(onEvent)
    if (stream.mode === 'shared') armSilence()

    const onVisibility = () => {
      if (document.visibilityState === 'visible') refetchAll()
    }
    document.addEventListener('visibilitychange', onVisibility)

    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      clearTimeout(silence)
      stream.close()
    }
  }, [queryClient])

  return createElement(ConnectionContext.Provider, { value: connection }, children)
}

/** The page's connection state; only inside a ConnectionProvider. */
export function useConnection(): Connection {
  const connection = useContext(ConnectionContext)
  if (connection === null) throw new Error('useConnection needs a ConnectionProvider above it')
  return connection
}
