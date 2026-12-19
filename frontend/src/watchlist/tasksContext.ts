// The Watchlist page's jobs (an import, a verification, a lookup) and its
// Databases choice, held for the whole page (WatchlistTasksProvider, mounted
// in the shell) so that leaving the Watchlist page and coming back keeps a
// running verification, its progress, Cancel and outcome. Kept apart from
// the provider so that the provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { WatchlistDatabase } from '../api/client'
import type { WatchlistJob } from './jobs'

export interface WatchlistTasks {
  importJob: WatchlistJob
  verifyJob: WatchlistJob
  lookupJob: WatchlistJob
  /** The databases Verify and Look up send (both ticked, as in Dash). */
  databases: WatchlistDatabase[]
  setDatabases: (databases: WatchlistDatabase[]) => void
}

export const WatchlistTasksContext = createContext<WatchlistTasks | null>(null)

/** The page's watchlist jobs, or null outside a WatchlistTasksProvider. */
export function useWatchlistTasksContext(): WatchlistTasks | null {
  return useContext(WatchlistTasksContext)
}
