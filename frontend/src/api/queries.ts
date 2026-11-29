// One hook per API route. Data is fetched once and kept until it is marked
// stale (staleTime Infinity) by ConnectionProvider: on a stream event, and
// every POLL_INTERVAL_MS while the page has no stream and the server answers.
// The queries carry no refetchInterval of their own. A refetch keeps the
// previous answer on screen: that is TanStack Query's behaviour for a refetch
// on the same key, and keepPreviousData is deliberately not used, because it
// would show one organism's samples under another's taxid while a new key loads.

import { skipToken, useQuery } from '@tanstack/react-query'

import { api, ApiError, type ReportRoute } from './client'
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

/** True for the answer the server gives when the card has left the panel. */
export function isGone(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404
}

/**
 * The samples behind one alert; fetched only when `enabled` and `taxid` is
 * set. A 404 means the card is no longer in the panel the server holds, and
 * asking again cannot change that, so it is not retried.
 */
export function useAlertSamples(taxid: number | null, enabled: boolean) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && failures < shared.retry,
    queryKey: keys.alertSamples(taxid ?? -1),
    queryFn: enabled && taxid !== null ? () => api.alertSamples(taxid) : skipToken,
  })
}

/**
 * The Organisms page of one sample, or of All Samples when `sample` is
 * undefined. Each sample has its own key and the previous one is never shown
 * while a new key loads. A 404 means the server holds no such sample, and
 * asking again cannot change that, so it is not retried; the error carries
 * the server's sentence (`ApiError.detail`).
 */
export function useOrganisms(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && failures < shared.retry,
    queryKey: keys.organisms(sample),
    queryFn: () => api.organisms(sample),
  })
}

/**
 * The Dashboard's tiles (and the quality card, the waiting banner and the
 * time the results last changed) of one sample, or of All Samples when
 * `sample` is undefined; a 404 (no such sample) is not retried, as for the
 * Organisms page.
 */
export function useDashboard(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && failures < shared.retry,
    queryKey: keys.dashboard(sample),
    queryFn: () => api.dashboard(sample),
  })
}

export function useSampleTable() {
  return useQuery({ ...shared, queryKey: keys.sampleTable, queryFn: api.sampleTable })
}

/** The Reports page of the whole run (GET /reports). */
export function useReports() {
  return useQuery({ ...shared, queryKey: keys.reports, queryFn: api.reports })
}

/**
 * The Quality Control view of one sample, or of All Samples when `sample` is
 * undefined; each sample has its own key and the previous one is never shown
 * while a new key loads. A 404 (no such sample) is not retried.
 */
export function useQc(sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && failures < shared.retry,
    queryKey: keys.qc(sample),
    queryFn: () => api.qc(sample),
  })
}

/** The Sample Breakdown (GET /qc/samples): the whole run, whatever sample is selected. */
export function useQcTable() {
  return useQuery({ ...shared, queryKey: keys.qcTable, queryFn: api.qcTable })
}

/**
 * The processing charts (GET /qc/charts): the whole run, whatever sample is
 * selected. Requested only while a component that calls this is mounted, so
 * the charts section asks for them when it is opened.
 */
export function useQcCharts() {
  return useQuery({ ...shared, queryKey: keys.qcCharts, queryFn: api.qcCharts })
}

export function useNotices() {
  return useQuery({ ...shared, queryKey: keys.notices, queryFn: api.notices })
}

/**
 * The Pathogen Report one control opens (`opening`, null: none, no request),
 * for the selected sample or All Samples (undefined). A 404 means the view the
 * control belongs to no longer shows that number, and asking again cannot
 * change that, so it is not retried; the error carries the server's sentence.
 */
export function usePathogenReport(opening: { kind: ReportRoute; key: number } | null, sample: string | undefined) {
  return useQuery({
    ...shared,
    retry: (failures: number, error: Error) => !isGone(error) && failures < shared.retry,
    queryKey: opening === null ? keys.reportAll : keys.report(opening.kind, opening.key, sample),
    queryFn: opening === null ? skipToken : () => api.report(opening.kind, opening.key, sample),
  })
}
