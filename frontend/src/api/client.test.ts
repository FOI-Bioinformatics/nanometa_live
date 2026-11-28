import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { api, ApiError } from './client'

function answer(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  }))
}

describe('api client', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('throws ApiError with the status on a non-2xx answer', async () => {
    vi.stubGlobal('fetch', answer(503, { detail: 'not ready' }))
    const err = await api.verdict().catch((e: unknown) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect((err as ApiError).status).toBe(503)
  })

  it('carries the detail sentence of a JSON error body, and none otherwise', async () => {
    vi.stubGlobal('fetch', answer(404, { detail: 'No sample named "x" in the current results.' }))
    const err = (await api.organisms('x').catch((e: unknown) => e)) as ApiError
    expect(err.detail).toBe('No sample named "x" in the current results.')
    vi.stubGlobal('fetch', answer(422, { detail: [{ msg: 'bad' }] }))
    expect(((await api.verdict().catch((e: unknown) => e)) as ApiError).detail).toBeNull()
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { status: 502 })))
    expect(((await api.verdict().catch((e: unknown) => e)) as ApiError).detail).toBeNull()
  })

  it('requests the organisms of all samples and of one sample by their paths', async () => {
    const fetchMock = answer(200, fixture('organisms', 'all_samples'))
    vi.stubGlobal('fetch', fetchMock)
    await api.organisms(undefined)
    await api.organisms('a b')
    expect(fetchMock.mock.calls.map((c) => (c as unknown[])[0]))
      .toEqual(['/api/v1/organisms', '/api/v1/samples/a%20b/organisms'])
  })

  it('requests with cache: no-store', async () => {
    const fetchMock = answer(200, fixture('verdict', 'standby'))
    vi.stubGlobal('fetch', fetchMock)
    await api.verdict()
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(init.cache).toBe('no-store')
  })

  it('requests each route by its relative path and returns the parsed body', async () => {
    const body = fixture('run_status', index.run_status[0])
    const fetchMock = answer(200, body)
    vi.stubGlobal('fetch', fetchMock)
    expect(await api.runStatus()).toEqual(body)
    await api.verdict()
    await api.samples()
    await api.alerts()
    await api.alertSamples(1392)
    await api.readiness()
    const urls = fetchMock.mock.calls.map((c) => (c as unknown as [string])[0])
    expect(urls).toEqual([
      '/api/v1/run/status',
      '/api/v1/verdict',
      '/api/v1/samples',
      '/api/v1/alerts',
      '/api/v1/alerts/1392/samples',
      '/api/v1/run/readiness',
    ])
  })

  it('rejects with the fetch error on a network failure, without retrying', async () => {
    const failure = new TypeError('Failed to fetch')
    const fetchMock = vi.fn(async () => { throw failure })
    vi.stubGlobal('fetch', fetchMock)
    await expect(api.samples()).rejects.toBe(failure)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

