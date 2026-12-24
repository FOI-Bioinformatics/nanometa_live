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
/** The polling interval, and the wait before a stream that ended for good is reopened. */
export const POLL_INTERVAL_MS = 10_000
export const EVENT_TYPES = ['hello', 'run.status', 'results.changed', 'config.changed',
  'samples.changed', 'verdict.changed', 'readiness.changed', 'resync', 'heartbeat',
  'job.progress', 'job.done', 'alerts.acknowledged'] as const
export type StreamEventType = (typeof EVENT_TYPES)[number]

/** The query keys each event type makes stale; 'all' means every query. */
export const INVALIDATES: Record<StreamEventType, 'all' | readonly (readonly unknown[])[]> = {
  'hello': 'all',
  'resync': 'all',
  // The Dashboard's tiles carry the waiting banner and the general alerts the
  // backlog, completion and error notices, which change with the run before
  // the results do. The Reports page follows the run too: MultiQC and the
  // Nextflow reports are written at the run's end into folders the results
  // fingerprint does not watch, and the end arrives as a run.status. So does
  // the QC view of a selection: chopper's counts, the batch snapshots and the
  // inbox count sit outside the watched folders. A Validation diagnosis
  // depends on whether a run is active (a memo hit costs milliseconds); the
  // validation prefix also holds the per-read detail, the Genome Coverage
  // section and the Consensus section, which state the same diagnosis. An
  // open coverage detail has a prefix of its own and follows the results,
  // the configuration and the sample list only (V20).
  // The Configuration form states whether a run keeps its folders, which a
  // run's start and end change without changing the configuration. The
  // Deployment page states an analysis that starts or runs (an import is
  // refused then, an export competes with it), and an organism is validated
  // only while none does.
  'run.status': [keys.runStatus, keys.dashboardAll, keys.notices, keys.reports, keys.qcViewAll,
    keys.validationAll, keys.config, keys.deploymentAll, keys.validationOffer],
  'results.changed': [keys.verdict, keys.alerts, keys.samples, keys.organismsAll,
    keys.dashboardAll, keys.sampleTable, keys.notices, keys.reportAll, keys.reports, keys.qcAll,
    keys.taxonomyAll, keys.validationAll, keys.validationCoverageDetailAll],
  // Every query whose answer depends on the configuration or the watchlist.
  // The run status is among them for its controls: whether Start is
  // available depends on the configuration about to be launched.
  // The Configuration form and the saved configurations among them, and the
  // Watchlist page: the event is published when the watchlist's version moves.
  // The Preparation page counts the genomes of the switched-on watchlist and
  // states the configured database; the Deployment page states offline mode.
  'config.changed': [keys.runStatus, keys.verdict, keys.alerts, keys.samples, keys.readiness, keys.organismsAll,
    keys.dashboardAll, keys.sampleTable, keys.notices, keys.reportAll, keys.reports, keys.qcAll,
    keys.taxonomyAll, keys.validationAll, keys.validationCoverageDetailAll, keys.configAll, keys.watchlistAll,
    keys.preparationAll, keys.deploymentAll, keys.validationOffer],
  // The Taxonomy chart follows the results, the configuration (the watchlist
  // marks watched taxa, the minimum-reads default) and the sample list (the
  // default minimum of All Samples scales with it); not the run status. The
  // Validation page states how many results other samples hold.
  // The Configuration form offers the detected samples as negative controls.
  'samples.changed': [keys.samples, keys.organismsAll, keys.dashboardAll, keys.sampleTable, keys.notices,
    keys.reportAll, keys.qcViewAll, keys.taxonomyAll, keys.validationAll, keys.validationCoverageDetailAll,
    keys.config],
  // The report reads the alert panel, which the verdict's change announces.
  // The sample list and the sample table state each sample's alerts, which
  // follow the watchlist and can change without the results.
  'verdict.changed': [keys.verdict, keys.alerts, keys.organismsAll, keys.reportAll, keys.samples, keys.sampleTable],
  // The run status's controls open Start only for a readiness result that
  // describes the session's configuration (the hub also publishes this
  // event when an equal result describes another configuration).
  'readiness.changed': [keys.readiness, keys.runStatus],
  'heartbeat': [],
  // A job's progress text or its outcome changed: the page refetches the job
  // it follows (the event's data is not read). A job that ended may have
  // started or stopped the run, which the hub also announces as run.status
  // on its next tick; the run status is refetched at once with the outcome.
  'job.progress': [keys.jobsAll],
  // A job that ended may have been a preparation or a genome job, which
  // change the Preparation page and the Watchlist page (its In Database and
  // Genome/BLAST columns, F14). The event carries no kind: the connection
  // asks GET /jobs which job ended and marks the two pages stale only for a
  // kind that can change them (jobEnds.ts), not after an export or a lookup.
  // Whether an organism can be validated is asked after every job: a
  // validation or a bundle import that ended was the reason it could not.
  'job.done': [keys.jobsAll, keys.runStatus, keys.validationOffer],
  // An alert was acknowledged, in either interface: the three queries that
  // state it. No count, card or verdict changed.
  'alerts.acknowledged': [keys.verdict, keys.alerts, keys.reportAll],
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
 * The EventSource reconnects by itself after a network error (readyState
 * CONNECTING), and is then left alone. The browser gives up on it for good
 * (readyState CLOSED) when the server answers with an HTTP error status or a
 * wrong content type, for instance in the seconds around a restart. Here this
 * client does more than sse_client.js, which keeps a dead stream: the holder
 * discards the closed source and opens a new one after POLL_INTERVAL_MS, and
 * again every POLL_INTERVAL_MS until one opens. It keeps the lock throughout,
 * so no second stream appears. The new source's `hello` reaches the other tabs
 * on the channel. close() cancels a pending reopen. An EventSource that
 * cannot be created is tried again in the same way. The holder posts each
 * event even when its own handler throws.
 */
export function openStream(onEvent: (type: StreamEventType) => void): Stream {
  if (!streamSupported()) return { mode: 'polling', close() {} }

  let closed = false
  let source: EventSource | null = null
  let reopen: ReturnType<typeof setTimeout> | undefined
  let release: (() => void) | null = null
  const abort = new AbortController()
  const channel = new BroadcastChannel(STREAM_NAME)
  channel.onmessage = (e: MessageEvent) => {
    if (!closed && isStreamEventType(e.data)) onEvent(e.data)
  }

  const scheduleReopen = () => {
    reopen = setTimeout(connect, POLL_INTERVAL_MS)
  }

  function connect() {
    reopen = undefined
    if (closed) return
    let opened: EventSource
    try {
      opened = new EventSource(STREAM_URL)
    } catch {
      scheduleReopen()             // keep the lock and try again
      return
    }
    source = opened
    for (const type of EVENT_TYPES) {
      opened.addEventListener(type, () => {
        if (closed) return
        try {
          onEvent(type)            // a channel does not deliver to its sender
        } finally {
          channel.postMessage(type)
        }
      })
    }
    opened.addEventListener('error', () => {
      if (closed || opened !== source || opened.readyState !== EventSource.CLOSED) return
      source = null                // already closed by the browser
      scheduleReopen()
    })
  }

  navigator.locks
    .request(STREAM_NAME, { signal: abort.signal }, () => {
      if (closed) return undefined
      connect()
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
      clearTimeout(reopen)
      source?.close()
      release?.()
      channel.close()
    },
  }
}
