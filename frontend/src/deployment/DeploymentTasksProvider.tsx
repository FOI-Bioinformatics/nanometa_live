import { useMemo, type ReactNode } from 'react'

import { DeploymentTasksContext, useDeploymentJob, type DeploymentTasks } from './tasksContext'

/**
 * Holds the Deployment page's jobs for every page, as the Preparation
 * page's are held (PreparationTasksProvider): a navigation away from the
 * Deployment page unmounts the page, not the export it follows, so returning
 * shows its progress, Cancel and outcome. A reload starts empty; the page
 * then takes up a running export from GET /jobs (useAdoptRunningJobs).
 */
export function DeploymentTasksProvider({ children }: { children: ReactNode }) {
  const exportJob = useDeploymentJob()
  const value = useMemo<DeploymentTasks>(() => ({ exportJob }), [exportJob])
  return <DeploymentTasksContext.Provider value={value}>{children}</DeploymentTasksContext.Provider>
}
