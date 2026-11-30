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
export type ValidationTab = 'blast' | 'coverage'

export function chosenTab(text: string | undefined): ValidationTab {
  return text === 'coverage' ? 'coverage' : 'blast'
}

/**
 * The confidence (MAPQ) filter and the depth threshold: their ranges and
 * defaults, Dash's number inputs' bounds and values, which the server also
 * applies (normalise_coverage_query in
 * nanometa_live/viewmodels/validation_coverage_detail.py).
 */
export const MAPQ = { min: 0, max: 60, initial: 0 } as const
export const DEPTH = { min: 1, max: 1000, initial: 10 } as const

/**
 * The whole number a field holds when it is one within `range`: optional
 * ASCII whitespace around ASCII digits with an optional sign, nothing else;
 * otherwise null. The browser refuses a number this does not accept before
 * Apply; the server normalises whatever reaches it anyway.
 */
export function wholeNumberIn(text: string, range: { min: number; max: number }): number | null {
  const m = /^[ \t\n\r\f\v]*([+-]?[0-9]+)[ \t\n\r\f\v]*$/.exec(text)
  if (m === null) return null
  const n = Number(m[1])
  return Number.isSafeInteger(n) && n >= range.min && n <= range.max ? n : null
}

/**
 * The number a control starts from: the URL's text when it is a whole number
 * within the range, otherwise the default.
 */
export function startingNumber(text: string | undefined, range: { min: number; max: number; initial: number }): string {
  const n = text === undefined ? null : wholeNumberIn(text, range)
  return String(n ?? range.initial)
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
