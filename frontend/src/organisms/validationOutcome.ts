// What is known of the validation followed, for the dialog and the page's
// notices: its organism, and how it ended.

import type { OnDemandResult } from '../api/client'
import { useValidationOffer, useValidationOutcome } from '../api/queries'
import { errorText } from '../watchlist/jobs'
import type { ValidationTasks } from './validationTasks'
import { OWN_WORDS } from './words'

export interface Outcome {
  jobId: string
  /** A level of configLevelStyle: 'success' is plain with a check, 'warning' and 'danger' a caution. */
  level: 'success' | 'info' | 'warning' | 'danger'
  text: string
  /** Announced at once (a failure) rather than when the reader pauses. */
  urgent: boolean
  /** Whether there is something to look at on the Validation page. */
  linked: boolean
  result?: OnDemandResult
}

/**
 * How the validation followed ended: the sentence and level the server gives
 * (GET /validation/on-demand/jobs/{id}); for one that failed or was
 * cancelled, or whose result the server no longer holds, the job's own
 * outcome. Once read it stays, although the server drops the job's record
 * after some minutes; that the job is unknown is said only when neither was
 * read. Null while it runs or its result is being read.
 */
export function useOutcome(tasks: ValidationTasks): Outcome | null {
  const { jobId, job, ended } = tasks.job
  const state = job.data?.state
  const read = useValidationOutcome(jobId, ended && state !== 'failed' && state !== 'cancelled')
  if (jobId === null || !ended) return null
  const text = job.data?.outcome_text ?? ''
  if (state === 'failed') return { jobId, level: 'danger', text, urgent: true, linked: false }
  if (state === 'cancelled') return { jobId, level: 'info', text, urgent: false, linked: false }
  const result = read.data
  if (result !== undefined) {
    return { jobId, level: result.level === 'info' ? 'success' : 'warning', text: result.sentence, urgent: false, linked: true, result }
  }
  if (!read.isError) return null
  if (state === 'done') return { jobId, level: 'info', text, urgent: false, linked: true }
  return { jobId, level: 'warning', text: errorText(job.error, OWN_WORDS.validateRequestFailed), urgent: false, linked: false }
}

/** The organism of the validation followed: the card's, or for one taken up the server's; null until it is known. */
export function useRunningOrganism(tasks: ValidationTasks): string | null {
  const offer = useValidationOffer(tasks.job.running && tasks.organism === null)
  return tasks.organism ?? offer.data?.running?.organism ?? null
}
