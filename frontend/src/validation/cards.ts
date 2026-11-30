// What the Validation page computes in the browser (plan 3e, "What the
// browser computes"): the card filter's and sort's applied choices, the
// cards' order and the export link of the view shown. No other rule.

import { API_BASE, validationPath, validationQuery, type ValidationResponse } from '../api/client'

type View = ValidationResponse['view']
type Row = View['rows'][number]

/** The filter value that shows every status (STATUS_FILTERS, viewmodels/validation.py). */
export const ALL = 'all'

/** Cards drawn before "Show all", as Dash's _CARD_LIST_INITIAL_LIMIT. */
export const CARD_CAP = 30

/**
 * The number of a row each numeric sort choice orders by, as
 * sort_results_validated_first reads the slim result dict
 * ("percent_identity_mean" is the row's identity_mean). Species sorts by
 * name; a choice not listed here orders by status alone, as Python's
 * `x.get(sort_key, 0)` does.
 */
const SORT_NUMBERS: Record<string, (r: Row) => number | null> = {
  percent_validated: (r) => r.percent_validated,
  validated_reads: (r) => r.validated_reads,
  percent_identity_mean: (r) => r.identity_mean,
}

/**
 * The rows in the order of sort_results_validated_first: status rank first
 * (Confirmed first), then by species ascending, or by the chosen number
 * descending with a number not measured as 0. The sort is stable, as
 * Python's is, so equal rows keep the server's order.
 */
export function sortRows(rows: readonly Row[], sort: string): Row[] {
  if (sort === 'species') {
    return [...rows].sort((a, b) => a.status_rank - b.status_rank || (a.species < b.species ? -1 : a.species > b.species ? 1 : 0))
  }
  const number = SORT_NUMBERS[sort] ?? (() => 0)
  return [...rows].sort((a, b) => a.status_rank - b.status_rank || (number(b) ?? 0) - (number(a) ?? 0))
}

/** The applied choice: the URL's text when it is one of `choices`, otherwise the first choice. */
export function chosen(text: string | undefined, choices: View['status_filters']): string {
  return choices.some((c) => c.value === text) ? (text as string) : (choices[0]?.value ?? '')
}

/** The CSV of the view shown: the selection, and the view and batch the server applied. */
export function validationExportHref(sample: string | null, batch: View['batch']): string {
  const query = batch.mode === 'batch' ? validationQuery({ view: 'batch', batch: batch.batch ?? undefined }) : ''
  return `${API_BASE}${validationPath(sample ?? undefined)}/export${query}`
}
