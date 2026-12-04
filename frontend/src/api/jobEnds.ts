// What a job's end makes the Preparation page and the Watchlist page read
// again. The event job.done carries no data a client reads (the channel
// between tabs relays the bare type), so its kind is not known from the
// event. Reading both pages again after every job (an export, a lookup, a
// run's start) re-read an opened 129-entry list, about 132 kB, each time. So
// on job.done the connection asks GET /jobs which jobs have ended: when a job
// of a kind that can change the pages (PAGE_CHANGING_KINDS) ended since the
// last look, both pages are marked stale. A job this tab follows reads its
// page again when it ends anyway (useFollowedJob); this covers a job another
// tab started.

import type { QueryClient } from '@tanstack/react-query'

import { api } from './client'
import { PAGE_CHANGING_KINDS } from './jobKinds'
import { keys } from './keys'

const PAGES = [keys.preparationAll, keys.watchlistAll] as const

/**
 * The handler of job.done for one connection. GET /jobs is read only while a
 * query of either page is in the cache (open, or kept to be shown again);
 * when it cannot be read, both pages are marked stale (the safe direction:
 * what is shown is read again). The first look after a page opened may count
 * a job that ended before it as new, which reads the page once more.
 */
export function watchJobEnds(queryClient: QueryClient): () => Promise<void> {
  let seen = new Set<string>()
  const markStale = () => {
    for (const queryKey of PAGES) void queryClient.invalidateQueries({ queryKey })
  }
  return async () => {
    const cache = queryClient.getQueryCache()
    if (PAGES.every((queryKey) => cache.findAll({ queryKey }).length === 0)) return
    let ended: string[]
    try {
      // A request of its own: a read of the list already under way may
      // predate this job's end (fetchQuery would share it), and the job
      // would then be counted on no later look. The event marked the cached
      // list stale, so its readers read it again themselves.
      const list = await api.jobs()
      ended = list.jobs.filter((j) => j.ended_at !== null && PAGE_CHANGING_KINDS.has(j.kind)).map((j) => j.id)
    } catch {
      markStale()
      return
    }
    const fresh = ended.some((id) => !seen.has(id))
    seen = new Set(ended)
    if (fresh) markStale()
  }
}
