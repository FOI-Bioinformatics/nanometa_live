import { useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback } from 'react'

/**
 * The selected sample, from the URL search parameter `sample`; null means All
 * Samples. The setter keeps the current page and every other parameter.
 */
export function useSelectedSample(): [string | null, (sample: string | null) => void] {
  // The root route's search, which validateRootSearch has checked; a
  // non-strict read would also see the raw value through a child route.
  const search = useSearch({ from: '__root__' })
  const navigate = useNavigate()
  const sample = typeof search.sample === 'string' ? search.sample : null
  const setSample = useCallback(
    (next: string | null) => {
      void navigate({ to: '.', search: (prev) => ({ ...prev, sample: next ?? undefined }) })
    },
    [navigate],
  )
  return [sample, setSample]
}
