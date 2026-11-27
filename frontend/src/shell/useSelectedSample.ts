import { useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback } from 'react'

/**
 * The selected sample, from the URL search parameter `sample`; null means All
 * Samples. The setter keeps the current page and every other parameter.
 */
export function useSelectedSample(): [string | null, (sample: string | null) => void] {
  const search = useSearch({ strict: false })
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
