// The Deployment page's jobs, held for the whole page
// (DeploymentTasksProvider, mounted in the shell) so that leaving the page
// and coming back keeps a running export, its progress, Cancel and outcome,
// and the request the export was started with: a confirmation of its
// readiness warnings, or the Replace offer of an exists refusal, sends that
// request again, never the form as it was reset by the navigation. Kept
// apart from the provider so that the provider's file exports a component
// only.

import { createContext, useContext } from 'react'

import type { DeploymentExportRequest, DeploymentJobAnswer, DeploymentVerifyRequest } from '../api/client'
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
  /** A bundle verification (`bundle_verify`), a dry run. */
  verifyJob: DeploymentJob
  /** What the followed verification checks; null for one taken up from GET /jobs. */
  verifySent: DeploymentVerifyRequest | null
  /** Record the request of the verification about to be sent. */
  sendVerify: (request: DeploymentVerifyRequest) => void
  /** A bundle import (`bundle_import`). */
  importJob: DeploymentJob
}

/** One deployment job runs at a time on the server: any of the page's running or asked for. */
export function anyDeploymentJobBusy(tasks: DeploymentTasks): boolean {
  return [tasks.exportJob, tasks.verifyJob, tasks.importJob].some((j) => j.running || j.pending !== null)
}

// When a deployment job ends, the page is read again: the lock it held, or
// an import's marker, is part of the view. The event job.done marks it too
// (api/jobEnds.ts); this covers a job whose event came before its record
// was read. An import also changes the Preparation, Watchlist and
// Configuration pages (the bundle's genomes, mappings, watchlist and
// configuration).
export const DEPLOYMENT_REFRESH: readonly (readonly unknown[])[] = [keys.deploymentAll]
export const IMPORT_REFRESH: readonly (readonly unknown[])[] = [
  keys.deploymentAll, keys.preparationAll, keys.watchlistAll, keys.configAll,
]

/** One job of the Deployment page; `refresh` is a constant (compared by identity). */
export function useDeploymentJob(refresh: readonly (readonly unknown[])[] = DEPLOYMENT_REFRESH): DeploymentJob {
  return useFollowedJob<DeploymentJobAnswer>(refresh)
}

export const DeploymentTasksContext = createContext<DeploymentTasks | null>(null)

/** The page's deployment jobs, or null outside a DeploymentTasksProvider. */
export function useDeploymentTasksContext(): DeploymentTasks | null {
  return useContext(DeploymentTasksContext)
}
