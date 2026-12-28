// What the Genome Coverage sub-tab computes in the browser (plan 3f, "What
// the browser computes"): the sub-tab and the chosen result from the URL,
// and the check of the two numbers before Apply (the export link of the view
// shown is in cards.ts).
// No other rule: the summary, the cards, their order and every word about
// the data are the API's.

import type { ValidationCoverageResponse } from '../api/client'

type Section = ValidationCoverageResponse['section']
type Entry = Section['entries'][number]

/** The sub-tabs the URL parameter `tab` names; absent or unknown is Sequence Matching. */
export type ValidationTab = 'blast' | 'coverage' | 'consensus'

export function chosenTab(text: string | undefined): ValidationTab {
  return text === 'coverage' || text === 'consensus' ? text : 'blast'
}

/**
 * The confidence (MAPQ) filter and the depth threshold: their ranges and
 * defaults, Dash's number inputs' bounds and values, which the server
 * applies (normalise_coverage_query in
 * nanometa_live/viewmodels/validation_coverage_detail.py).
 */
export const MAPQ = { min: 0, max: 60, initial: 0 } as const
export const DEPTH = { min: 1, max: 1000, initial: 10 } as const

type NumberRange = { min: number; max: number; initial: number }

/**
 * The integer a text holds by the server's query grammar (_int_value): an
 * optional sign and one to nine ASCII digits, with the six ASCII whitespace
 * characters around them; otherwise null.
 */
function integerText(text: string): number | null {
  const m = /^[ \t\n\r\v\f]*([+-]?[0-9]{1,9})[ \t\n\r\v\f]*$/.exec(text)
  return m === null ? null : Number(m[1])
}

/**
 * The whole number a field holds when Apply may take it as is: one integer
 * by the server's grammar within `range` (coverage_number_accepted);
 * otherwise null, and the browser refuses it before Apply.
 */
export function wholeNumberIn(text: string, range: { min: number; max: number }): number | null {
  const n = integerText(text)
  return n !== null && n >= range.min && n <= range.max ? n : null
}

/**
 * The number a control starts from: what the server applies to the URL's
 * text (normalise_coverage_query): the default when there is no text or it
 * is not one integer, the nearest bound when it lies outside the range.
 * Held to tests/fixtures/api/rules.coverage_numbers.json.
 */
export function startingNumber(text: string | undefined, range: NumberRange): string {
  const n = text === undefined ? null : integerText(text)
  return String(n === null ? range.initial : Math.min(Math.max(n, range.min), range.max))
}

/** One sample of the result choice: its label as the API sends it and its entries, in the API's order. */
export interface CoverageSample {
  sample: string
  label: string
  entries: Entry[]
}

/** The API's selector sections, each with the entries of its sample. */
export function coverageSamples(section: Section): CoverageSample[] {
  return section.selector.map((group) => ({
    sample: group.sample,
    label: group.label,
    entries: section.entries.filter((e) => e.sample === group.sample),
  }))
}

/**
 * The result shown: the URL's key when it is an entry; with no key, the
 * first entry (the current interface's default); with a key that is not an
 * entry (it left the view), none, so that no other result is shown in its
 * place (final review F1 of plan 3e). `gone` says the last case.
 */
export function chosenCoverage(section: Section, key: string | undefined): { entry: Entry | null; gone: boolean } {
  if (key === undefined) return { entry: section.entries[0] ?? null, gone: false }
  const entry = section.entries.find((e) => e.key === key) ?? null
  return { entry, gone: entry === null && section.entries.length > 0 }
}
