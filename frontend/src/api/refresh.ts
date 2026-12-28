// Reading a query again when a stream event says its answer changed.
//
// TanStack Query's default discards a request in flight and starts another.
// With events that come faster than a route answers, every answer is then
// discarded and the page keeps its old content, unmarked, until the events
// pause. Here a request in flight is left to finish, so the page is updated,
// and because it may have been answered before the change the event announces,
// the query is read once more after it, however many events came meanwhile.

import type { QueryClient, QueryKey } from '@tanstack/react-query'

export interface Refresher {
  /** Mark every query under `queryKey` stale and read the shown ones again. */
  refresh: (queryKey: QueryKey) => void
  stop: () => void
}

export function createRefresher(queryClient: QueryClient): Refresher {
  const cache = queryClient.getQueryCache()
  const again = new Set<string>()   // hashes of the queries to read once more when their request ends
  const unsubscribe = cache.subscribe(({ type, query }) => {
    if (type === 'removed') again.delete(query.queryHash)
    if (type !== 'updated' || query.state.fetchStatus !== 'idle' || !again.delete(query.queryHash)) return
    // After the library has finished with the request that just ended.
    void Promise.resolve().then(() => queryClient.invalidateQueries({ queryKey: query.queryKey, exact: true }))
  })
  return {
    refresh: (queryKey) => {
      for (const query of cache.findAll({ queryKey })) {
        if (query.state.fetchStatus !== 'idle') again.add(query.queryHash)
      }
      void queryClient.invalidateQueries({ queryKey }, { cancelRefetch: false })
    },
    stop: () => {
      unsubscribe()
      again.clear()
    },
  }
}
