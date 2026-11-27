// Typed client for the read-only API under /api/v1. It does not retry:
// TanStack Query decides when a failed request is repeated.

import type { components } from './schema'

type Schemas = components['schemas']
export type RunStatusResponse = Schemas['RunStatusResponse']
export type VerdictResponse = Schemas['VerdictResponse']
export type SamplesResponse = Schemas['SamplesResponse']
export type AlertsResponse = Schemas['AlertsResponse']
export type AlertSamplesResponse = Schemas['AlertSamplesResponse']
export type ReadinessResponse = Schemas['ReadinessResponse']
export type Health = Schemas['Health']

/** The server answered, with a status outside 200-299. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const BASE = '/api/v1'

// A network failure rejects with the error fetch raised.
async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    cache: 'no-store',
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw new ApiError(response.status, `GET ${BASE}${path} answered HTTP ${response.status}`)
  }
  return (await response.json()) as T
}

export const api = {
  health: () => get<Health>('/health'),
  runStatus: () => get<RunStatusResponse>('/run/status'),
  verdict: () => get<VerdictResponse>('/verdict'),
  samples: () => get<SamplesResponse>('/samples'),
  alerts: () => get<AlertsResponse>('/alerts'),
  alertSamples: (taxid: number) => get<AlertSamplesResponse>(`/alerts/${encodeURIComponent(taxid)}/samples`),
  readiness: () => get<ReadinessResponse>('/run/readiness'),
}
