import { useMemo, type ReactNode } from 'react'

import { PreparationTasksContext, usePreparationJob, type PreparationTasks } from './tasksContext'

/**
 * Holds the Preparation page's jobs for every page, as the Watchlist's are
 * held (WatchlistTasksProvider): a navigation away from the Preparation page
 * unmounts the page, not the preparation it follows, so returning shows its
 * progress, Cancel and outcome. A reload starts empty; the page then takes
 * up a running preparation from GET /jobs (useAdoptRunningJobs).
 */
export function PreparationTasksProvider({ children }: { children: ReactNode }) {
  const runJob = usePreparationJob()
  const downloadJob = usePreparationJob()
  const importJob = usePreparationJob()
  const value = useMemo<PreparationTasks>(() => ({ runJob, downloadJob, importJob }), [runJob, downloadJob, importJob])
  return <PreparationTasksContext.Provider value={value}>{children}</PreparationTasksContext.Provider>
}
