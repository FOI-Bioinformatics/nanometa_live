// The Preparation page's jobs, held for the whole page
// (PreparationTasksProvider, mounted in the shell) so that leaving the
// Preparation page and coming back keeps a running preparation, its
// progress, Cancel and outcome. Kept apart from the provider so that the
// provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { PrepJobAnswer } from '../api/client'
import { keys } from '../api/queries'
import { useFollowedJob, type FollowedJob } from '../watchlist/jobs'

export type PreparationJob = FollowedJob<PrepJobAnswer>

export interface PreparationTasks {
  /** A stage or Run All (job kind `preparation`). */
  runJob: PreparationJob
  /** One genome fetched (job kind `genome_download`). */
  downloadJob: PreparationJob
  /** Genomes imported from a folder, an archive or mapped files (job kind `genome_import`). */
  importJob: PreparationJob
}

// When a preparation or a genome job ends, the page is read again, and the
// Watchlist page too: its In Database and Genome/BLAST columns follow the
// mappings and the genomes (F14). The event job.done marks both as well
// after a job of these kinds (api/jobEnds.ts); this covers a job whose event
// came before its record was read.
const REFRESH: readonly (readonly unknown[])[] = [keys.preparationAll, keys.watchlistAll]

/** One job of the Preparation page. */
export function usePreparationJob(): PreparationJob {
  return useFollowedJob<PrepJobAnswer>(REFRESH)
}

export const PreparationTasksContext = createContext<PreparationTasks | null>(null)

/** The page's preparation jobs, or null outside a PreparationTasksProvider. */
export function usePreparationTasksContext(): PreparationTasks | null {
  return useContext(PreparationTasksContext)
}
