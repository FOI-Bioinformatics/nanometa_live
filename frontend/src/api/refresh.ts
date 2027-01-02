// Reading a query again when stream events say its answer changed.
//
// One hub tick announces one change as several events (results.changed, then
// samples.changed and verdict.changed), about a millisecond apart, and each
// makes overlapping queries stale. The keys of the events that arrive within
// COALESCE_MS of the first are therefore collected and read once, after the
// window. The window is counted from its first event and is not extended by
// later ones, so a steady stream of events cannot hold a read back. The read
// is sent after every event it stands for, so its answer holds what each of
// them announced; an event after the window opens the next one. Reading at
// the first event and ignoring the rest would save the wait, but the page
// cannot tell an event of the same tick from one of a later tick (the channel
// between tabs carries the bare type), and would then miss a change.
//
// TanStack Query's default discards a request in flight and starts another.
// With events that come faster than a route answers, every answer is then
// discarded and the page keeps its old content, unmarked, until the events
// pause. Here a request in flight is left to finish, so the page is updated,
// and because it may have been answered before the change the event announces,
// the query is read once more after it, however many events came meanwhile. A
// request sent after the event was received (a component that mounted in the
// window, a reconnect that read everything) already covers it.

import { hashKey, type Query, type QueryClient, type QueryKey } from '@tanstack/react-query'

/** How long the keys of events are collected before they are read. */
export const COALESCE_MS = 30

export interface Refresher {
  /** Mark every query under each of `queryKeys` stale and read the shown ones again, after COALESCE_MS. */
  refresh: (queryKeys: readonly QueryKey[]) => void
  stop: () => void
}

export function createRefresher(queryClient: QueryClient): Refresher {
  const cache = queryClient.getQueryCache()
  const again = new Set<string>()   // hashes of the queries to read once more when their request ends
  const collected = new Map<string, { queryKey: QueryKey; event: number }>()
  const sentAfter = new WeakMap<Query, number>()   // the number of events received when a query's request was sent
  let events = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  const unsubscribe = cache.subscribe((change) => {
    const { type, query } = change
    if (type === 'removed') again.delete(query.queryHash)
    if (type === 'updated' && change.action.type === 'fetch') sentAfter.set(query, events)
    if (type !== 'updated' || query.state.fetchStatus !== 'idle' || !again.delete(query.queryHash)) return
    // After the library has finished with the request that just ended.
    void Promise.resolve().then(() => queryClient.invalidateQueries({ queryKey: query.queryKey, exact: true }))
  })

  const read = () => {
    timer = undefined
    const stale = [...collected.values()]
    collected.clear()
    for (const { queryKey, event } of stale) {
      for (const query of cache.findAll({ queryKey })) {
        if (query.state.fetchStatus !== 'idle' && (sentAfter.get(query) ?? 0) < event) again.add(query.queryHash)
      }
      void queryClient.invalidateQueries({ queryKey }, { cancelRefetch: false })
    }
  }

  return {
    refresh: (queryKeys) => {
      if (queryKeys.length === 0) return
      events += 1
      for (const queryKey of queryKeys) collected.set(hashKey(queryKey), { queryKey, event: events })
      timer ??= setTimeout(read, COALESCE_MS)
    },
    stop: () => {
      unsubscribe()
      clearTimeout(timer)
      collected.clear()
      again.clear()
    },
  }
}
