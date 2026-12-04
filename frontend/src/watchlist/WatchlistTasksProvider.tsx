import { useMemo, useState, type ReactNode } from 'react'

import type { WatchlistDatabase } from '../api/client'
import { useWatchlistJob } from './jobs'
import { WatchlistTasksContext, type WatchlistTasks } from './tasksContext'

/**
 * Holds the Watchlist page's jobs and its Databases choice for every page,
 * as the export the Dashboard follows is held (ExportFollowProvider): a
 * navigation away from the Watchlist page unmounts the page, not the
 * verification or the import it follows, so returning shows its progress,
 * Cancel and outcome. A reload starts empty; the page then takes up a
 * running job from GET /jobs (useAdoptRunningJobs).
 */
export function WatchlistTasksProvider({ children }: { children: ReactNode }) {
  const importJob = useWatchlistJob()
  const verifyJob = useWatchlistJob()
  // A lookup changes nothing on the watchlist: its end reads nothing again,
  // neither through this follow nor through job.done (api/jobEnds.ts).
  const lookupJob = useWatchlistJob(false)
  const [databases, setDatabases] = useState<WatchlistDatabase[]>(['ncbi', 'gtdb'])
  const value = useMemo<WatchlistTasks>(
    () => ({ importJob, verifyJob, lookupJob, databases, setDatabases }),
    [importJob, verifyJob, lookupJob, databases],
  )
  return <WatchlistTasksContext.Provider value={value}>{children}</WatchlistTasksContext.Provider>
}
