// One hook per API route. Data is fetched once and kept until it is marked
// stale (staleTime Infinity) by ConnectionProvider: on a stream event, and
// every POLL_INTERVAL_MS while the page has no stream and the server answers.
// The queries carry no refetchInterval of their own. A refetch keeps the
// previous answer on screen: that is TanStack Query's behaviour for a refetch
// on the same key, and keepPreviousData is deliberately not used, because it
// would show one organism's samples under another's taxid while a new key loads.

import { skipToken, useQuery } from '@tanstack/react-query'

import { api } from './client'
import { keys } from './keys'

export { keys }

const shared = { staleTime: Infinity, retry: 2, refetchOnWindowFocus: false } as const

export function useRunStatus() {
  return useQuery({ ...shared, queryKey: keys.runStatus, queryFn: api.runStatus })
}

export function useVerdict() {
  return useQuery({ ...shared, queryKey: keys.verdict, queryFn: api.verdict })
}

export function useSamples() {
  return useQuery({ ...shared, queryKey: keys.samples, queryFn: api.samples })
}

export function useAlerts() {
  return useQuery({ ...shared, queryKey: keys.alerts, queryFn: api.alerts })
}

export function useReadiness() {
  return useQuery({ ...shared, queryKey: keys.readiness, queryFn: api.readiness })
}

/** The samples behind one alert; fetched only when `enabled` and `taxid` is set. */
export function useAlertSamples(taxid: number | null, enabled: boolean) {
  return useQuery({
    ...shared,
    queryKey: keys.alertSamples(taxid ?? -1),
    queryFn: enabled && taxid !== null ? () => api.alertSamples(taxid) : skipToken,
  })
}
