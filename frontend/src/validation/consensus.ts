// What the Consensus sub-tab computes in the browser: the chosen result from
// the URL and the selector's sections, and the FASTA's address. The rows,
// their order, the default result and every word about the data are the
// API's.

import { API_BASE, validationResultPath, type ValidationConsensusResponse } from '../api/client'

type View = ValidationConsensusResponse['consensus']
type Row = View['rows'][number]

/** One sample of the result choice: its label as the API sends it and its rows, in the API's order. */
export interface ConsensusSample {
  sample: string
  label: string
  rows: Row[]
}

/** The API's sample sections, each with the rows of its sample. */
export function consensusSamples(view: View): ConsensusSample[] {
  return view.groups.map((group) => ({
    sample: group.sample,
    label: group.label,
    rows: view.rows.filter((r) => r.sample_id === group.sample),
  }))
}

/**
 * The result shown: the URL's key when it is a row; with no key, the API's
 * default (the first result with a sequence); with a key that is not a row
 * (it left the view), none, and `gone` says so.
 */
export function chosenConsensus(view: View, key: string | undefined): { row: Row | null; gone: boolean } {
  if (key === undefined) return { row: view.rows.find((r) => r.key === view.default_key) ?? null, gone: false }
  const row = view.rows.find((r) => r.key === key) ?? null
  return { row, gone: row === null && view.rows.length > 0 }
}

/** The consensus FASTA of one result (an attachment the server names). */
export function consensusFastaHref(row: Row): string {
  return `${API_BASE}${validationResultPath(row.sample_id, row.taxid)}/consensus.fasta`
}
