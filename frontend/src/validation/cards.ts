// What the Validation page computes in the browser (plan 3e, "What the
// browser computes"): the card filter's and sort's applied choices, the
// cards' and the table's order, the per-read selector's entries and the
// links of the view shown (the Genome Coverage sub-tab's own rules are in
// coverage.ts). No other rule.

import {
  API_BASE, validationCoveragePath, validationPath, validationQuery, validationReadsPath, type ValidationConsensusResponse,
  type ValidationCoverageResponse, type ValidationResponse, type ValidationSettingsText,
} from '../api/client'
import { consensusFastaHref } from './consensus'
import { WORDS } from './words'

type View = ValidationResponse['view']
type Row = View['rows'][number]

/** The filter value that shows every status (STATUS_FILTERS, viewmodels/validation.py). */
export const ALL = 'all'

/** Cards drawn before "Show all", as Dash's _CARD_LIST_INITIAL_LIMIT. */
export const CARD_CAP = 30

/**
 * The number of a row each numeric sort choice orders by, as
 * Python's sort_rows (viewmodels/validation.py) reads the slim result dict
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
 * The rows in the order of Python's sort_rows: status rank first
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

/** The view settings the server applied: the batch shown, or none for the cumulative view. */
export function appliedView(batch: View['batch']): ValidationSettingsText {
  return batch.mode === 'batch' ? { view: 'batch', batch: batch.batch ?? undefined } : {}
}

/** The CSV of the view shown: the selection, and the view and batch the server applied. */
export function validationExportHref(sample: string | null, batch: View['batch']): string {
  return `${API_BASE}${validationPath(sample ?? undefined)}/export${validationQuery(appliedView(batch))}`
}

/** The TSV of every read of one BLAST result, in the view the server applied. */
export function readsExportHref(row: Row, batch: View['batch']): string {
  return `${API_BASE}${validationReadsPath(row.sample_id, row.taxid)}/export${validationQuery(appliedView(batch))}`
}

/** The CSV of the Genome Coverage section shown: the selection, and the view and batch the server applied. */
export function coverageExportHref(sample: string | null, batch: ValidationCoverageResponse['batch']): string {
  return `${API_BASE}${validationCoveragePath(sample ?? undefined)}/export${validationQuery(appliedView(batch))}`
}

/**
 * Where the page's three exports and the consensus FASTA lead: the API's
 * routes. The catalogue's examples lead to a blank page instead, so that an
 * example never downloads the current run's results.
 */
export interface ExportHrefs {
  report: (sample: string | null, batch: View['batch']) => string
  reads: (row: Row, batch: View['batch']) => string
  coverage: (sample: string | null, batch: ValidationCoverageResponse['batch']) => string
  fasta: (row: ValidationConsensusResponse['consensus']['rows'][number]) => string
}

export const API_EXPORTS: ExportHrefs = {
  report: validationExportHref, reads: readsExportHref, coverage: coverageExportHref, fasta: consensusFastaHref,
}

/** One sample of the per-read choice: its label as the API sends it and its entries. */
export interface ReadSample {
  sample: string
  label: string
  entries: { label: string; row: Row }[]
}

/**
 * The per-read choice (ruling T9-a): for each of the view's read_groups, in
 * order, the sample with its label as sent, and one entry per organism of
 * that sample (its first result), ordered by status rank as the current
 * interface orders them (app/tabs/validation_render.py detail_options), labelled
 * "{species} (taxid N)", or "taxid N" for a result the view could not name
 * (the view then sends that text as its species).
 */
export function readSamples(view: View): ReadSample[] {
  return view.read_groups.map((group) => {
    const firsts = new Map<number, Row>()
    for (const r of view.rows) {
      if (r.sample_id === group.sample && !firsts.has(r.taxid)) firsts.set(r.taxid, r)
    }
    const entries = [...firsts.values()].sort((a, b) => a.status_rank - b.status_rank).map((row) => {
      const unnamed = row.species === WORDS.readEntryUnnamed(row.taxid)
      return { row, label: unnamed ? row.species : WORDS.readEntry(row.species, row.taxid) }
    })
    return { sample: group.sample, label: group.label, entries }
  })
}

/**
 * The result the per-read detail shows: the URL's key when it is an entry;
 * with no key, the first entry; with a key that is not an entry (it left the
 * view), none, so that no other result is shown in its place (final review
 * F1). `gone` says the last case.
 */
export function chosenRead(samples: readonly ReadSample[], key: string | undefined): { row: Row | null; gone: boolean } {
  const entries = samples.flatMap((s) => s.entries.map((e) => e.row))
  if (key === undefined) return { row: entries[0] ?? null, gone: false }
  const row = entries.find((r) => r.key === key) ?? null
  return { row, gone: row === null && entries.length > 0 }
}
