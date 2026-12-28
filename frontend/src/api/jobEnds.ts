// What a job's end makes the pages read again. The event job.done carries
// no data a client reads (the channel between tabs relays the bare type), so
// its kind is not known from the event. Reading every page again after every
// job (an export, a lookup, a run's start) re-read an opened 129-entry list,
// about 132 kB, each time. So on job.done the connection asks GET /jobs which
// jobs have ended, and marks stale only the pages the kinds that ended since
// the last look can change: the Preparation page and the Watchlist page
// (PAGE_CHANGING_KINDS), the Configuration page (CONFIGURATION_CHANGING_KINDS),
// the Deployment page (DEPLOYMENT_KINDS) and the pages that show a validation's
// result (VALIDATION_KINDS). A job this tab follows reads
// its page again when it ends anyway (useFollowedJob); this covers a job
// another tab started.

import type { QueryClient } from '@tanstack/react-query'

import { api } from './client'
import { CONFIGURATION_CHANGING_KINDS, DEPLOYMENT_KINDS, PAGE_CHANGING_KINDS, VALIDATION_KINDS } from './jobKinds'
import { keys } from './keys'

/** Where the result of an on-demand validation is shown. */
export const VALIDATION_RESULT_PAGES: readonly (readonly unknown[])[] = [
  keys.organismsAll, keys.validationAll, keys.validationCoverageDetailAll, keys.alerts, keys.reportAll,
]

/** The pages a job of `kind` can change, by their query prefixes. */
function pagesChangedBy(kind: string): readonly (readonly unknown[])[] {
  const pages: (readonly unknown[])[] = []
  if (PAGE_CHANGING_KINDS.has(kind)) pages.push(keys.preparationAll, keys.watchlistAll)
  if (CONFIGURATION_CHANGING_KINDS.has(kind)) pages.push(keys.configAll)
  if (DEPLOYMENT_KINDS.has(kind)) pages.push(keys.deploymentAll)
  if (VALIDATION_KINDS.has(kind)) pages.push(...VALIDATION_RESULT_PAGES)
  return pages
}

// Without the alerts and the Pathogen Report: a validation's result also
// arrives as results.changed, so they need no look at the jobs of their own.
const PAGES = [keys.preparationAll, keys.watchlistAll, keys.configAll, keys.deploymentAll,
  keys.organismsAll, keys.validationAll] as const

/**
 * The handler of job.done for one connection. GET /jobs is read only while a
 * query of one of these pages is in the cache (open, or kept to be shown
 * again); when it cannot be read, every such page is marked stale (the safe
 * direction: what is shown is read again). The first look after a page
 * opened may count a job that ended before it as new, which reads the page
 * once more.
 */
export function watchJobEnds(queryClient: QueryClient): () => Promise<void> {
  let seen = new Set<string>()
  const markStale = (pages: readonly (readonly unknown[])[]) => {
    for (const queryKey of pages) void queryClient.invalidateQueries({ queryKey })
  }
  return async () => {
    const cache = queryClient.getQueryCache()
    if (PAGES.every((queryKey) => cache.findAll({ queryKey }).length === 0)) return
    let ended: { id: string; kind: string }[]
    try {
      // A request of its own: a read of the list already under way may
      // predate this job's end (fetchQuery would share it), and the job
      // would then be counted on no later look. The event marked the cached
      // list stale, so its readers read it again themselves.
      const list = await api.jobs()
      ended = list.jobs.filter((j) => j.ended_at !== null && pagesChangedBy(j.kind).length > 0)
    } catch {
      markStale(PAGES)
      return
    }
    const fresh = ended.filter((j) => !seen.has(j.id))
    seen = new Set(ended.map((j) => j.id))
    const pages = new Map<string, readonly unknown[]>()
    for (const job of fresh) for (const page of pagesChangedBy(job.kind)) pages.set(JSON.stringify(page), page)
    markStale([...pages.values()])
  }
}
