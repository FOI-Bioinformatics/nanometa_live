// The two filter rules of the Organisms page, one definition each in Python
// (normalise_organism_filters and select_organism_rows in
// nanometa_live/viewmodels/organisms.py), reproduced here and tested against
// the case file tests/fixtures/api/rules.organism_filter.json. Limits,
// defaults and offered ranks are not constants here: every organisms response
// carries them as `filters`.

import type { components } from '../api/schema'

export type OrganismFilters = components['schemas']['OrganismFiltersView']

export interface FilterValues {
  ranks: string[]
  min: number
  top: number
}

// The grammar is stated in the docstring of normalise_organism_filters
// (nanometa_live/viewmodels/organisms.py). Only six ASCII characters are
// stripped; String.prototype.trim would also strip U+00A0, U+FEFF, U+3000,
// U+2028 and others, which Python's rule keeps.
const STRIPPED = ' \t\n\r\f\v'

export function stripAscii(text: string): string {
  let start = 0
  let end = text.length
  while (start < end && STRIPPED.includes(text[start])) start += 1
  while (end > start && STRIPPED.includes(text[end - 1])) end -= 1
  return text.slice(start, end)
}

const NUMBER = /^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/

/** A finite number, or null when `value` does not read as one (a bool never does). */
function readNumber(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null
  if (typeof value !== 'string') return null
  const text = stripAscii(value)
  if (!NUMBER.test(text)) return null
  const number = Number(text)
  return Number.isFinite(number) ? number : null
}

function normaliseRanks(raw: unknown, filters: OrganismFilters): string[] {
  // A string is one code and is not split; a list holds codes.
  const items: unknown[] = Array.isArray(raw) ? raw : typeof raw === 'string' ? [raw] : []
  const chosen = new Set(items.filter((c): c is string => typeof c === 'string').map(stripAscii))
  const ranks = filters.ranks_offered.map((o) => o.code).filter((code) => chosen.has(code))
  return ranks.length > 0 ? ranks : [...filters.default_ranks]
}

function normaliseMin(raw: unknown, filters: OrganismFilters): number {
  const fallback = filters.default_min_abundance
  const number = readNumber(raw)
  if (number === null) return fallback
  // + 0 turns -0 into 0.
  return Math.min(Math.max(number, 0), filters.min_abundance_max) + 0
}

function normaliseTop(raw: unknown, filters: OrganismFilters): number {
  const number = readNumber(raw)
  // Missing, zero, unreadable and fractional values are the default.
  if (number === null || number === 0 || !Number.isInteger(number)) return filters.default_top
  return Math.min(Math.max(number, filters.top_min), filters.top_max)
}

/**
 * Raw filter inputs (a URL, in practice only texts) to the values selectRows
 * takes. Same rule as normalise_organism_filters: unknown codes and
 * duplicates are dropped and an empty choice is the default ranks, in the
 * order the page offers them; a missing or unreadable minimum is the default,
 * a negative one 0, one above the maximum the maximum; a missing, zero or
 * unreadable `top` is the default and any other integer is brought to the
 * nearer limit.
 */
export function normaliseFilters(
  raw: { ranks: unknown; min: unknown; top: unknown },
  filters: OrganismFilters,
): FilterValues {
  return {
    ranks: normaliseRanks(raw.ranks, filters),
    min: normaliseMin(raw.min, filters),
    top: normaliseTop(raw.top, filters),
  }
}

/**
 * The loaded rows that pass the filters: rank in `ranks`, abundance at least
 * `min`, the first `top`. The rows keep the order the API sent them in (most
 * reads first, ties in report order); nothing is sorted here. Takes values
 * normaliseFilters has produced and applies no fallback: no ranks select
 * nothing.
 */
export function selectRows<R extends { rank: string; abundance: number }>(
  rows: readonly R[],
  { ranks, min, top }: FilterValues,
): R[] {
  const wanted = new Set(ranks)
  return rows.filter((r) => wanted.has(r.rank) && r.abundance >= min).slice(0, top)
}
