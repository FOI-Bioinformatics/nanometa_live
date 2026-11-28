// The Organisms page's view state, which lives in the URL: `ranks` (one
// repeated key per code, ?ranks=S&ranks=G), `min` and `top`. Values are read
// by the shared rule (normaliseFilters) against the `filters` block of the
// response, and a value equal to its default is not written. The root
// parameter `sample` is never touched.

import { normaliseFilters, type FilterValues, type OrganismFilters } from './filter'

/** The router's search object: texts, and an array of texts for a repeated key. */
export type RawSearch = Record<string, unknown>

export function readOrganismSearch(search: RawSearch, filters: OrganismFilters): FilterValues {
  return normaliseFilters({ ranks: search.ranks, min: search.min, top: search.top }, filters)
}

function sameSet(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x) => b.includes(x))
}

/**
 * `prev` with the three parameters set from `values`; a parameter whose
 * normalised value equals the default is removed. Other keys are kept as
 * they are.
 */
export function writeOrganismSearch(
  prev: RawSearch,
  values: FilterValues,
  filters: OrganismFilters,
): RawSearch {
  const next: RawSearch = { ...prev }
  delete next.ranks
  delete next.min
  delete next.top
  const wanted = normaliseFilters(values, filters)
  if (!sameSet(wanted.ranks, filters.default_ranks)) next.ranks = wanted.ranks
  if (wanted.min !== filters.default_min_abundance) next.min = String(wanted.min)
  if (wanted.top !== filters.default_top) next.top = String(wanted.top)
  return next
}
