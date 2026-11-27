// One hook per API route. Data is fetched once and kept until an event from
// the shared stream marks it stale (staleTime Infinity); in polling mode each
// query is refetched every POLL_INTERVAL_MS instead. A refetch keeps the
// previous answer on screen: that is TanStack Query's behaviour for a refetch
// on the same key, and keepPreviousData is deliberately not used, because it
// would show one organism's samples under another's taxid while a new key loads.

import { skipToken, useQuery } from '@tanstack/react-query'

import { api } from './client'
import { POLL_INTERVAL_MS, useConnection } from './connection'
import { keys } from './keys'

export { keys }

function useShared() {
  const polling = useConnection() === 'polling'
  return {
    staleTime: Infinity,
    retry: 2,
    refetchOnWindowFocus: false,
    refetchInterval: polling ? POLL_INTERVAL_MS : false,
  } as const
}

export function useRunStatus() {
  return useQuery({ ...useShared(), queryKey: keys.runStatus, queryFn: api.runStatus })
}

export function useVerdict() {
  return useQuery({ ...useShared(), queryKey: keys.verdict, queryFn: api.verdict })
}

export function useSamples() {
  return useQuery({ ...useShared(), queryKey: keys.samples, queryFn: api.samples })
}

export function useAlerts() {
  return useQuery({ ...useShared(), queryKey: keys.alerts, queryFn: api.alerts })
}

export function useReadiness() {
  return useQuery({ ...useShared(), queryKey: keys.readiness, queryFn: api.readiness })
}

/** The samples behind one alert; fetched only when `enabled` and `taxid` is set. */
export function useAlertSamples(taxid: number | null, enabled: boolean) {
  return useQuery({
    ...useShared(),
    queryKey: keys.alertSamples(taxid ?? -1),
    queryFn: enabled && taxid !== null ? () => api.alertSamples(taxid) : skipToken,
  })
}
