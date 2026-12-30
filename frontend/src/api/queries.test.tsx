import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConnectionProvider } from './connection'
import { ApiError } from './client'
import {
  START_RECHECK_MS,
  keys,
  useAlertSamples,
  useAlerts,
  useOrganisms,
  useReadiness,
  useRunStatus,
  useSamples,
  useVerdict,
} from './queries'
import { COALESCE_MS } from './refresh'

function mount(ui: ReactNode) {
  const client = new QueryClient()
  render(
    <QueryClientProvider client={client}>
      <ConnectionProvider>{ui}</ConnectionProvider>
    </QueryClientProvider>,
  )
  return client
}

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}

describe('queries', () => {
  let fetchMock: ReturnType<typeof vi.fn>
  beforeEach(() => {
    vi.useFakeTimers()
    installStreamFakes()
    fetchMock = vi.fn(async () => Response.json(fixture('run_status', 'standby')))
    vi.stubGlobal('fetch', fetchMock)
  })
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('uses staleTime Infinity, two retries and no refetch on focus', async () => {
    function User() {
      useRunStatus()
      return null
    }
    const client = mount(<User />)
    await settle()
    const observer = client.getQueryCache().find({ queryKey: keys.runStatus })?.observers[0]
    expect(observer?.options.staleTime).toBe(Infinity)
    const retry = observer?.options.retry as (failures: number, error: Error) => boolean
    expect([0, 1, 2].map((n) => retry(n, new TypeError('Failed to fetch')))).toEqual([true, true, false])
    // Not answered in time: once more, so that the view is marked within about a minute.
    expect([0, 1].map((n) => retry(n, new DOMException('late', 'TimeoutError')))).toEqual([true, false])
    expect(observer?.options.refetchOnWindowFocus).toBe(false)
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/run/status', expect.anything())
  })

  it('reads the run status again every 10 s only while the reason of Start ends without an event', async () => {
    const standby = fixture('run_status', 'standby')
    const status = (recheck: boolean) => ({
      ...standby,
      controls: { ...standby.controls, start: { available: !recheck, label: 'Start', reason: recheck ? 'busy' : null, recheck } },
    })
    let recheck = false
    fetchMock.mockImplementation(async (url: string) =>
      Response.json(url === '/api/v1/run/status' ? status(recheck) : { status: 'ok' }))
    const reads = () => fetchMock.mock.calls.filter(([url]) => url === '/api/v1/run/status').length
    const pass = (ms: number) => act(async () => {
      await vi.advanceTimersByTimeAsync(ms)
    })
    function User() {
      return <span data-testid="start">{useRunStatus().data?.controls.start.available ? 'on' : 'off'}</span>
    }
    const client = new QueryClient()
    render(<QueryClientProvider client={client}><User /></QueryClientProvider>)
    await settle()
    expect(reads()).toBe(1)
    await pass(60_000)
    expect(reads()).toBe(1)                          // an event marks it stale, nothing else

    recheck = true
    await act(async () => {
      await client.invalidateQueries({ queryKey: keys.runStatus })
    })
    expect(reads()).toBe(2)
    await pass(START_RECHECK_MS - 1)
    expect(reads()).toBe(2)
    await pass(1)
    expect(reads()).toBe(3)
    expect(document.querySelector('[data-testid="start"]')?.textContent).toBe('off')

    recheck = false                                  // the lock was released: no event says so
    await pass(START_RECHECK_MS + 100)               // and the answer is drawn
    expect(reads()).toBe(4)
    expect(document.querySelector('[data-testid="start"]')?.textContent).toBe('on')
    await pass(60_000)
    expect(reads()).toBe(4)
  })

  it('fetches the samples of an alert only when enabled and given a taxid', async () => {
    function User({ taxid, enabled }: { taxid: number | null; enabled: boolean }) {
      useAlertSamples(taxid, enabled)
      return null
    }
    mount(
      <>
        <User taxid={null} enabled />
        <User taxid={1392} enabled={false} />
      </>,
    )
    await settle()
    expect(fetchMock).not.toHaveBeenCalled()

    mount(<User taxid={1392} enabled />)
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/alerts/1392/samples', expect.anything())
  })

  it('keeps the previous answer on screen while it refetches', async () => {
    function Epoch() {
      const { data, isFetching } = useRunStatus()
      return <span data-testid="epoch">{`${data?.epoch ?? 'none'} ${isFetching ? 'fetching' : 'idle'}`}</span>
    }
    const client = mount(<Epoch />)
    await settle()
    const shown = () => document.querySelector('[data-testid="epoch"]')?.textContent
    const epoch = fixture('run_status', 'standby').epoch
    expect(shown()).toBe(`${epoch} idle`)
    fetchMock.mockImplementation(() => new Promise(() => {}))
    await act(async () => {
      void client.invalidateQueries()
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(shown()).toBe(`${epoch} fetching`)
  })

  it('keys an alert under the alerts prefix, so an alerts invalidation reaches it', () => {
    expect(keys.alertSamples(7).slice(0, 1)).toEqual([...keys.alerts])
  })

  it("a new sample starts from loading, not from the previous sample's rows", async () => {
    const first = fixture('organisms', 'one_sample')
    fetchMock.mockImplementation(async (url: string) =>
      url === '/api/v1/samples/a/organisms' ? Response.json(first) : new Promise(() => {}))
    function Rows({ sample }: { sample: string | undefined }) {
      const { data } = useOrganisms(sample)
      return <span data-testid="rows">{data === undefined ? 'loading' : data.view.sample}</span>
    }
    const client = new QueryClient()
    const tree = (sample: string | undefined) => (
      <QueryClientProvider client={client}>
        <ConnectionProvider><Rows sample={sample} /></ConnectionProvider>
      </QueryClientProvider>
    )
    const view = render(tree('a'))
    await settle()
    const shown = () => document.querySelector('[data-testid="rows"]')?.textContent
    expect(shown()).toBe(first.view.sample)
    view.rerender(tree('b'))
    await settle()
    expect(shown()).toBe('loading')
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/samples/b/organisms', expect.anything())
    view.rerender(tree(undefined))
    await settle()
    expect(shown()).toBe('loading')
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/organisms', expect.anything())
  })

  it('keys All Samples apart from a sample of any name, under one prefix', () => {
    expect(keys.organisms(undefined)).not.toEqual(keys.organisms('all'))
    expect(keys.organisms('all')).not.toEqual(keys.organisms('sample'))
    expect(keys.organisms('x').slice(0, 1)).toEqual(keys.organisms(undefined).slice(0, 1))
    expect(keys.organisms('x').slice(0, 1)).toEqual([...keys.organismsAll])
  })

  it('encodes a sample name in the request path', async () => {
    function User() {
      useOrganisms('a b/c?')
      return null
    }
    mount(<User />)
    await settle()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/samples/a%20b%2Fc%3F/organisms', expect.anything())
  })

  async function eventRefetchesOrganisms(type: string) {
    fetchMock.mockImplementation(async () => Response.json(fixture('organisms', 'one_sample')))
    function Users() {
      useOrganisms(undefined)
      useOrganisms('a')
      return null
    }
    mount(<Users />)
    await settle()
    const count = (url: string) => fetchMock.mock.calls.filter((c) => c[0] === url).length
    expect(count('/api/v1/organisms')).toBe(1)
    expect(count('/api/v1/samples/a/organisms')).toBe(1)
    await act(async () => {
      FakeEventSource.instances[0].emit(type)
      await vi.advanceTimersByTimeAsync(COALESCE_MS)
    })
    expect(count('/api/v1/organisms'), type).toBe(2)
    expect(count('/api/v1/samples/a/organisms'), type).toBe(2)
  }

  it('results.changed marks every organisms query stale', () => eventRefetchesOrganisms('results.changed'))
  it('samples.changed marks every organisms query stale', () => eventRefetchesOrganisms('samples.changed'))
  it('verdict.changed marks every organisms query stale', () => eventRefetchesOrganisms('verdict.changed'))

  async function countsAfterConfigChanged() {
    fetchMock.mockImplementation(async () => Response.json(fixture('run_status', 'standby')))
    function Users() {
      useRunStatus()
      useVerdict()
      useAlerts()
      useAlertSamples(1392, true)
      useSamples()
      useReadiness()
      useOrganisms(undefined)
      useOrganisms('a')
      return null
    }
    mount(<Users />)
    await settle()
    const count = (url: string) => fetchMock.mock.calls.filter((c) => c[0] === url).length
    const urls = ['/api/v1/run/status', '/api/v1/verdict', '/api/v1/alerts', '/api/v1/alerts/1392/samples',
      '/api/v1/samples', '/api/v1/run/readiness', '/api/v1/organisms', '/api/v1/samples/a/organisms']
    for (const url of urls) expect(count(url), url).toBe(1)
    await act(async () => {
      FakeEventSource.instances[0].emit('config.changed')
      await vi.advanceTimersByTimeAsync(COALESCE_MS)
    })
    return Object.fromEntries(urls.map((url) => [url, count(url)]))
  }

  it('config.changed marks verdict, alerts, samples, readiness and every organisms query stale', async () => {
    const after = await countsAfterConfigChanged()
    expect(after['/api/v1/verdict']).toBe(2)
    expect(after['/api/v1/alerts']).toBe(2)
    expect(after['/api/v1/alerts/1392/samples']).toBe(2)
    expect(after['/api/v1/samples']).toBe(2)
    expect(after['/api/v1/run/readiness']).toBe(2)
    expect(after['/api/v1/organisms']).toBe(2)
    expect(after['/api/v1/samples/a/organisms']).toBe(2)
  })

  // Plan 4a Task 8: the run status carries the run controls, and whether
  // Start is available depends on the configuration about to be launched.
  it('config.changed marks the run status stale: its controls follow the configuration', async () => {
    const after = await countsAfterConfigChanged()
    expect(after['/api/v1/verdict']).toBe(2)   // the event did arrive
    expect(after['/api/v1/run/status']).toBe(2)
  })

  it('an unknown sample (404) is not retried', async () => {
    const detail = 'No sample named "x" in the current results.'
    fetchMock.mockImplementation(async () => Response.json({ detail }, { status: 404 }))
    let error: unknown
    function User() {
      error = useOrganisms('x').error
      return null
    }
    mount(<User />)
    await settle()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(404)
    expect((error as ApiError).detail).toBe(detail)
  })
})
