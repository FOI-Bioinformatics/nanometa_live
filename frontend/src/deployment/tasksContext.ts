// The Deployment page's jobs, held for the whole page
// (DeploymentTasksProvider, mounted in the shell) so that leaving the page
// and coming back keeps a running export, its progress, Cancel and outcome.
// Kept apart from the provider so that the provider's file exports a
// component only.

import { createContext, useContext } from 'react'

import type { DeploymentJobAnswer } from '../api/client'
import { keys } from '../api/queries'
import { useFollowedJob, type FollowedJob } from '../watchlist/jobs'

export type DeploymentJob = FollowedJob<DeploymentJobAnswer>

export interface DeploymentTasks {
  /** A bundle export (job kind `bundle_export`). */
  exportJob: DeploymentJob
}

// When a deployment job ends, the page is read again: the lock it held, or
// an import's marker, is part of the view. The event job.done marks it too
// (api/jobEnds.ts); this covers a job whose event came before its record
// was read.
const REFRESH: readonly (readonly unknown[])[] = [keys.deploymentAll]

/** One job of the Deployment page. */
export function useDeploymentJob(): DeploymentJob {
  return useFollowedJob<DeploymentJobAnswer>(REFRESH)
}

export const DeploymentTasksContext = createContext<DeploymentTasks | null>(null)

/** The page's deployment jobs, or null outside a DeploymentTasksProvider. */
export function useDeploymentTasksContext(): DeploymentTasks | null {
  return useContext(DeploymentTasksContext)
}
