import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { api, ApiError, READ_TIMEOUT_MS } from './client'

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

  it('abandons a read that is not answered in time, with a TimeoutError', async () => {
    vi.useFakeTimers()
    try {
      vi.stubGlobal('fetch', vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
      })))
      for (const read of [() => api.verdict(), () => api.config()]) {
        const outcome = read().then(() => 'answered', (error: unknown) => (error as Error).name)
        await vi.advanceTimersByTimeAsync(READ_TIMEOUT_MS)
        expect(await outcome).toBe('TimeoutError')
      }
      // The caller's own signal still aborts it, with the caller's reason.
      const caller = new AbortController()
      const aborted = api.health(caller.signal).catch((error: unknown) => (error as Error).name)
      caller.abort()
      expect(await aborted).toBe('AbortError')
      expect(vi.getTimerCount()).toBe(0)
    } finally {
      vi.useRealTimers()
    }
  })

  it('the configuration routes: writes are guarded like post, a 409 is an answer, the reads carry their query', async () => {
    const view = fixture('configuration', 'default')
    const fetchMock = answer(200, view)
    vi.stubGlobal('fetch', fetchMock)
    await api.configApply('v1', { analysis_name: 'a', blast_validation: true, negative_control_samples: ['b'] })
    await api.configReset('v1')
    await api.configPresetSave('x y')
    await api.configPresetLoad('x/y', 'v1')
    await api.configPresetDelete('x y')
    await api.configOffline(true)
    await api.configPathCheck('kraken_db', '/a b&c')
    await api.configFolders({ path: '~' })
    await api.configFolders({ field: 'kraken_db' })
    const calls = fetchMock.mock.calls.map((c) => c as unknown as [string, RequestInit])
    expect(calls.map(([url, init]) => `${init.method ?? 'GET'} ${url}`)).toEqual([
      'PUT /api/v1/config', 'POST /api/v1/config/reset', 'POST /api/v1/config/presets',
      'POST /api/v1/config/presets/x%2Fy/load', 'DELETE /api/v1/config/presets/x%20y', 'PUT /api/v1/config/offline',
      'GET /api/v1/config/path-check?field=kraken_db&text=%2Fa+b%26c', 'GET /api/v1/config/folders?path=%7E',
      'GET /api/v1/config/folders?field=kraken_db',
    ])
    for (const [, init] of calls.slice(0, 6)) expect(init.credentials).toBe('same-origin')
    expect(JSON.parse(calls[0][1].body as string)).toEqual(
      { version: 'v1', values: { analysis_name: 'a', blast_validation: true, negative_control_samples: ['b'] } })
    expect(calls[4][1].body).toBeUndefined()

    // GET /config answers its 409 (the view could not be built) as a body; a 403 throws with its sentence.
    vi.stubGlobal('fetch', answer(409, fixture('configuration', 'error')))
    expect((await api.config()).refusal).not.toBeNull()
    vi.stubGlobal('fetch', answer(409, fixture('configuration', 'stale')))
    expect((await api.configApply('old', {})).status).toBe(409)
    vi.stubGlobal('fetch', answer(403, { detail: 'not here', code: 'loopback', reload: false }))
    const err = (await api.config().catch((e: unknown) => e)) as ApiError
    expect([err.status, err.detail, err.reload]).toEqual([403, 'not here', false])
  })
})
