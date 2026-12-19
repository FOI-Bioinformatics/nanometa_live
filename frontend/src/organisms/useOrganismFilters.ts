import { useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback, useMemo } from 'react'

import { normaliseFilters, type FilterValues, type OrganismFilters } from './filter'
import { readOrganismSearch, writeOrganismSearch, type RawSearch } from './search'

/**
 * The page's filter values, read from the URL by the shared rule (so they are
 * the normalised values), with the two ways to change them. A change replaces
 * the current history entry and keeps every other parameter, the sample
 * included. `values` keeps its identity while the URL's three parameters do.
 */
export function useOrganismFilters(filters: OrganismFilters) {
  const search = useSearch({ strict: false }) as RawSearch
  const navigate = useNavigate()
  const ranksKey = JSON.stringify(search.ranks ?? null)
  const { min, top } = search
  const values = useMemo(
    () => readOrganismSearch({ ranks: search.ranks, min, top }, filters),
    // The key stands for the array: a new array with the same codes is no change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ranksKey, min, top, filters],
  )
  const set = useCallback(
    (next: FilterValues) => {
      void navigate({
        to: '.',
        replace: true,
        search: (prev) => writeOrganismSearch(prev as RawSearch, next, filters) as typeof prev,
      })
    },
    [navigate, filters],
  )
  const reset = useCallback(
    () => set(normaliseFilters({ ranks: undefined, min: undefined, top: undefined }, filters)),
    [set, filters],
  )
  return { values, set, reset }
}
