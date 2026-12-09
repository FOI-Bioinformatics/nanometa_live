// The Deployment page's jobs, held for the whole page
// (DeploymentTasksProvider, mounted in the shell) so that leaving the page
// and coming back keeps a running export, its progress, Cancel and outcome,
// and the request the export was started with: a confirmation of its
// readiness warnings, or the Replace offer of an exists refusal, sends that
// request again, never the form as it was reset by the navigation. Kept
// apart from the provider so that the provider's file exports a component
// only.

import { createContext, useContext } from 'react'

import type { DeploymentExportRequest, DeploymentJobAnswer } from '../api/client'
import { keys } from '../api/queries'
import { useFollowedJob, type FollowedJob } from '../watchlist/jobs'

export type DeploymentJob = FollowedJob<DeploymentJobAnswer>

/** The request of the export this page follows, and whether its refusal offers Replace. */
export interface ExportRequestState {
  /**
   * The request the followed export (or its refusal) answers; null for an
   * export taken up from GET /jobs (another tab, a reload), whose request
   * this tab does not know.
   */
  sent: DeploymentExportRequest | null
  /** The last request was refused because the file exists: Replace resends `sent` with replace set. */
  offered: boolean
  /** Record the request about to be sent; the offer is withdrawn. */
  send: (request: DeploymentExportRequest) => void
  /** The request was refused with `exists`. */
  offer: () => void
}

export interface DeploymentTasks {
  /** A bundle export (job kind `bundle_export`). */
  exportJob: DeploymentJob
  exportRequest: ExportRequestState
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
