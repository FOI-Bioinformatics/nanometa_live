// The on-demand validation this page follows and the dialog that starts it,
// held for the whole page (ValidationTasksProvider, mounted in the shell) so
// that leaving the Organisms page keeps a running validation, its progress,
// Cancel and outcome. Kept apart from the provider so that the provider's
// file exports a component only.

import { createContext, useContext } from 'react'

import type { JobsResponse, JobView, OnDemandJobAnswer, OnDemandRequest } from '../api/client'
import { VALIDATION_RESULT_PAGES } from '../api/jobEnds'
import { keys } from '../api/queries'
import type { FollowedJob } from '../watchlist/jobs'

/** The organism whose card was pressed. */
export interface ValidateTarget {
  /** The number its reads are counted under in this sample. */
  taxid: number
  /** The watched card's entry (two can be counted under one number, R20); undefined for an unwatched organism. */
  entryId?: string
  name: string
  reads: number
  /** The sample in view when it was pressed (null: all samples together), whose reads these are. */
  sample: string | null
}

/** What a card validates, as one text: an attribute of its button. */
export function targetKey(target: Omit<ValidateTarget, 'sample'>): string {
  return `${target.taxid}|${target.entryId ?? ''}`
}

/** The job kind of api/on_demand_jobs.py. */
export const VALIDATION_KIND = 'on_demand_validation'

/** What a validation's end makes the pages read again; a constant (compared by identity). */
export const VALIDATION_REFRESH: readonly (readonly unknown[])[] = [...VALIDATION_RESULT_PAGES, keys.validationOffer]

/** The queued or running validation in the list of the server's jobs. */
export function runningValidation(jobs: JobsResponse | undefined): JobView | undefined {
  return jobs?.jobs.find((j) => j.kind === VALIDATION_KIND && (j.state === 'queued' || j.state === 'running'))
}

export interface ValidationTasks {
  job: Omit<FollowedJob<OnDemandJobAnswer>, 'start' | 'adopt' | 'clear'>
  /** The organism of the validation this tab started; null for one taken up, which the server names. */
  organism: string | null
  /** The organism the dialog is open for; null while it is closed. */
  target: ValidateTarget | null
  /**
   * Where the validation is stated: in the open dialog when it was shown
   * running there, else on the page. One that ended before the dialog was
   * opened stays stated on the page.
   */
  place: 'dialog' | 'page'
  close: () => void
  /** Ask for a validation of `target`; its organism is the one named until the next. */
  start: (target: ValidateTarget, request: OnDemandRequest) => Promise<void>
  /** Follow a validation of this server that this page does not (a reload, another tab). */
  takeUp: (jobs: JobsResponse | undefined) => void
  /** Let go of the validation that ended: it is stated no more. */
  letGo: () => void
}

export const ValidationTasksContext = createContext<ValidationTasks | null>(null)

/** The page's on-demand validation, or null outside a ValidationTasksProvider. */
export function useValidationTasks(): ValidationTasks | null {
  return useContext(ValidationTasksContext)
}

/** Opens the dialog for the organism of a card, in the sample in view. */
export type OpenValidation = (card: Omit<ValidateTarget, 'sample'>) => void

/**
 * The function that opens the dialog for an organism. Apart from the tasks, so
 * that the cards are not drawn again at each progress of a validation.
 */
export const ValidateOpener = createContext<OpenValidation | null>(null)

/** The function that opens the dialog, or null outside the shell (the catalogue): a card then shows no control. */
export function useValidateOpener(): OpenValidation | null {
  return useContext(ValidateOpener)
}
