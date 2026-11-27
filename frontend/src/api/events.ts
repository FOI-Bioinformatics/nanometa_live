// The shared event stream, the same protocol as nanometa_live/app/assets/sse_client.js.
//
// HTTP/1.1 allows about six connections per origin across all tabs of a
// browser profile, and an open EventSource holds one for as long as its tab
// lives. So one tab per profile, the holder of the Web Lock STREAM_NAME, opens
// the stream and posts each event type, as a bare string, on a BroadcastChannel
// of the same name; every other tab, Dash or React, listens on the channel.
// A channel does not deliver to its sender, so the holder calls its own
// handler directly. Events are invalidation signals: no payload is read.
//
// Without Web Locks or BroadcastChannel (Web Locks need a secure context, so a
// page at http://<LAN address> lacks them) no stream is opened and the caller
// polls instead.

import { keys } from './keys'

export const STREAM_NAME = 'nanometa-sse'
export const STREAM_URL = '/api/v1/events'
export const EVENT_TYPES = ['hello', 'run.status', 'results.changed', 'samples.changed',
  'verdict.changed', 'readiness.changed', 'resync', 'heartbeat'] as const
export type StreamEventType = (typeof EVENT_TYPES)[number]

/** The query keys each event type makes stale; 'all' means every query. */
export const INVALIDATES: Record<StreamEventType, 'all' | readonly (readonly unknown[])[]> = {
  'hello': 'all',
  'resync': 'all',
  'run.status': [keys.runStatus],
  'results.changed': [keys.verdict, keys.alerts, keys.samples],
  'samples.changed': [keys.samples],
  'verdict.changed': [keys.verdict, keys.alerts],
  'readiness.changed': [keys.readiness],
  'heartbeat': [],
}

const KNOWN: ReadonlySet<unknown> = new Set(EVENT_TYPES)

function isStreamEventType(value: unknown): value is StreamEventType {
  return KNOWN.has(value)
}

/** True when this page can share one stream with the other tabs. */
export function streamSupported(): boolean {
  return typeof navigator !== 'undefined'
    && typeof navigator.locks?.request === 'function'
    && typeof globalThis.BroadcastChannel === 'function'
}

export interface Stream {
  mode: 'shared' | 'polling'
  close(): void
}

/**
 * Join the shared stream. `onEvent` receives every event type, from this tab's
 * own EventSource while it holds the lock and from the channel otherwise.
 *
 * As in sse_client.js the holder keeps the lock until the tab closes; here
 * close() also ends it, so a component that unmounts hands the stream to the
 * next waiting tab. A request still waiting is withdrawn, and a grant that
 * arrives after close() returns at once without opening a stream.
 *
 * The EventSource reconnects by itself after a network error. When the browser
 * gives up on it (an HTTP error status or a wrong content type) it is not
 * reopened and the lock is kept, as sse_client.js does; the caller then sees
 * no further events.
 */
export function openStream(onEvent: (type: StreamEventType) => void): Stream {
  if (!streamSupported()) return { mode: 'polling', close() {} }

  let closed = false
  let source: EventSource | null = null
  let release: (() => void) | null = null
  const abort = new AbortController()
  const channel = new BroadcastChannel(STREAM_NAME)
  channel.onmessage = (e: MessageEvent) => {
    if (!closed && isStreamEventType(e.data)) onEvent(e.data)
  }

  navigator.locks
    .request(STREAM_NAME, { signal: abort.signal }, () => {
      if (closed) return undefined
      const opened = new EventSource(STREAM_URL)
      source = opened
      for (const type of EVENT_TYPES) {
        opened.addEventListener(type, () => {
          if (closed) return
          onEvent(type)              // a channel does not deliver to its sender
          channel.postMessage(type)
        })
      }
      return new Promise<void>((resolve) => {
        release = resolve
      })
    })
    .catch((err: unknown) => {
      if (!(err instanceof DOMException && err.name === 'AbortError')) throw err
    })

  return {
    mode: 'shared',
    close() {
      if (closed) return
      closed = true
      abort.abort()
      source?.close()
      release?.()
      channel.close()
    },
  }
}
