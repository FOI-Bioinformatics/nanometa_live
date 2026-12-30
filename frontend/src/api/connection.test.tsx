import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, within } from '@testing-library/react'
import { StrictMode, type ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import {
  FakeBroadcastChannel,
  FakeEventSource,
  installStreamFakes,
  type StreamFakes,
  uninstallStreamFakes,
} from '../test/streamFakes'
import {
  ConnectionProvider,
  FixedConnectionProvider,
  HEARTBEAT_TIMEOUT_MS,
  POLL_INTERVAL_MS,
  useConnection,
  useLastContact,
  WALL_CHECK_MS,
} from './connection'
import { EVENT_TYPES, INVALIDATES, STREAM_NAME } from './events'
import { keys } from './keys'
import { useAlerts, useDashboard, useNotices, useRunStatus, useSamples, useSampleTable, useVerdict } from './queries'
import { COALESCE_MS } from './refresh'

function Probe() {
  return <span data-testid="conn">{useConnection()}</span>
}

function RunStatusUser() {
  useRunStatus()
  return null
}

function tree(client: QueryClient, extra?: ReactNode) {
  return (
    <QueryClientProvider client={client}>
      <ConnectionProvider>
        <Probe />
        {extra}
      </ConnectionProvider>
    </QueryClientProvider>
  )
}

function mountTab(extra?: ReactNode) {
  const client = new QueryClient()
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  const view = render(tree(client, extra))
  return {
    client,
    invalidate,
    view,
    state: () => within(view.container).getByTestId('conn').textContent,
  }
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

async function emit(source: FakeEventSource, type: string) {
  await act(async () => {
    source.emit(type)
    await vi.advanceTimersByTimeAsync(0)
  })
}

function setVisibility(value: 'hidden' | 'visible') {
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => value })
  document.dispatchEvent(new Event('visibilitychange'))
}

const ALL: unknown[] = []
const HEALTH = { status: 'ok', version: 'test', api: 'v1' }
const HEALTH_URL = '/api/v1/health'

// A server the test controls: /health answers ('up'), fails ('down'), or
// waits until the test settles it ('hang'); a waiting request rejects with an
// AbortError when its signal is aborted, as fetch does. Every other route
// answers, or waits for ever while `slowRunStatus` is set.
type Health = 'up' | 'down' | 'hang'
let health: Health
let slowRunStatus: boolean
let hung: Array<(answered: boolean) => void>
let signals: AbortSignal[]
let fetchMock: ReturnType<typeof vi.fn>

function stubServer() {
  health = 'down'
  slowRunStatus = false
  hung = []
  signals = []
  fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    if (url !== HEALTH_URL) {
      if (slowRunStatus && url === '/api/v1/run/status') return new Promise<Response>(() => {})
      return Response.json(fixture('run_status', 'standby'))
    }
    if (init?.signal) signals.push(init.signal)
    if (health === 'up') return Response.json(HEALTH)
    if (health === 'down') throw new TypeError('Failed to fetch')
    return new Promise<Response>((resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new DOMException('The operation was aborted.', 'AbortError')))
      hung.push((answered) => (answered ? resolve(Response.json(HEALTH)) : reject(new TypeError('Failed to fetch'))))
    })
  })
  vi.stubGlobal('fetch', fetchMock)
}

/** Probes sent and not aborted. */
const liveProbes = () => signals.filter((sig) => !sig.aborted).length

const calls = (url: string) => fetchMock.mock.calls.filter((c) => c[0] === url).length
const probes = () => calls(HEALTH_URL)
const allCount = (spy: ReturnType<typeof mountTab>['invalidate']) =>
  spy.mock.calls.filter((c) => c[0] === undefined).length

describe('ConnectionProvider', () => {
  let fakes: StreamFakes
  beforeEach(() => {
    vi.useFakeTimers()
    fakes = installStreamFakes()
    stubServer()
  })
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('invalidates exactly the keys mapped to each event type', async () => {
    const tab = mountTab()
    await advance(0)
    const source = FakeEventSource.instances[0]
    for (const type of EVENT_TYPES) {
      tab.invalidate.mockClear()
      await emit(source, type)
      const mapped = INVALIDATES[type]
      if (mapped !== 'all') await advance(COALESCE_MS)   // an event's keys are read after the window
      const expected = mapped === 'all' ? [ALL] : mapped.map((queryKey) => [{ queryKey }, { cancelRefetch: false }])
      expect(tab.invalidate.mock.calls, type).toEqual(expected)
    }
    expect(INVALIDATES.heartbeat).toEqual([])
  })

  it('events faster than a route answers still update the page, and the last event is not lost', async () => {
    const tab = mountTab(<RunStatusUser />)
    await advance(0)
    const source = FakeEventSource.instances[0]
    await emit(source, 'hello')
    await advance(0)
    // From here each answer takes 250 ms and says how many requests came before it.
    let sent = 0
    let answered = 0
    fetchMock.mockImplementation((url: string) => {
      if (url !== '/api/v1/run/status') return Promise.resolve(Response.json(HEALTH))
      const body = { ...fixture('run_status', 'standby'), server_time: ++sent }
      return new Promise<Response>((resolve) => setTimeout(() => { answered += 1; resolve(Response.json(body)) }, 250))
    })
    const shown = () => (tab.client.getQueryData(keys.runStatus) as { server_time: number }).server_time
    for (let i = 0; i < 10; i++) {
      await emit(source, 'run.status')
      await advance(200)
    }
    expect(shown()).toBeLessThan(100)             // updated while the events went on
    expect(sent - answered).toBeLessThanOrEqual(1) // no request was thrown away
    const before = sent
    await emit(source, 'run.status')               // arrives while a request is in flight
    await advance(1_000)
    expect(sent).toBe(before + 1)                  // asked once more, after that request
    expect(shown()).toBe(sent)
  })

  describe('the events of one hub tick', () => {
    // The Dashboard's queries, on a server whose answers take 100 ms.
    const ROUTES = ['/verdict', '/alerts', '/samples', '/dashboard', '/dashboard/samples', '/run/notices', '/run/status']
    function Dashboard() {
      useVerdict(); useAlerts(); useSamples(); useDashboard(undefined); useSampleTable(); useNotices(); useRunStatus()
      return null
    }
    const reads = () => Object.fromEntries(ROUTES.map((r) => [r, calls(`/api/v1${r}`)]))
    const each = (n: number, status = n) => ({ ...Object.fromEntries(ROUTES.map((r) => [r, n])), '/run/status': status })

    async function dashboard() {
      mountTab(<Dashboard />)
      fetchMock.mockImplementation(() => new Promise<Response>((resolve) => {
        setTimeout(() => resolve(Response.json(fixture('run_status', 'standby'))), 100)
      }))
      await advance(0)
      await advance(1_000)
      fetchMock.mockClear()
      return FakeEventSource.instances[0]
    }

    it('one tick, one read per route', async () => {
      const source = await dashboard()
      for (const type of ['results.changed', 'samples.changed', 'verdict.changed']) {
        await emit(source, type)
        await advance(3)
      }
      await advance(1_000)
      expect(reads()).toEqual(each(1, 0))
      fetchMock.mockClear()
      for (const type of ['run.status', 'results.changed', 'config.changed', 'samples.changed', 'verdict.changed']) {
        await emit(source, type)
      }
      await advance(1_000)
      expect(reads()).toEqual(each(1))
    })

    it('an event after the coalesced read still causes a read, once the request in flight has ended', async () => {
      const source = await dashboard()
      await emit(source, 'results.changed')
      await emit(source, 'verdict.changed')
      await advance(COALESCE_MS)
      expect(reads()['/verdict']).toBe(1)
      await emit(source, 'verdict.changed')           // the next tick; the first read is unanswered
      await advance(1_000)
      expect(reads()).toEqual({ ...each(1, 0), '/verdict': 2, '/alerts': 2, '/samples': 2, '/dashboard/samples': 2 })
      await emit(source, 'verdict.changed')           // and one after every answer
      await advance(1_000)
      expect(reads()['/verdict']).toBe(3)
    })

    it('a steady stream of events does not hold the read back', async () => {
      const source = await dashboard()
      for (let ms = 0; ms < COALESCE_MS; ms += 10) {
        await emit(source, 'verdict.changed')
        await advance(10)
      }
      expect(reads()['/verdict']).toBe(1)
    })

    it('hello in the window restarts the requests in flight at once, and they are not read again after it', async () => {
      const source = await dashboard()
      await emit(source, 'verdict.changed')
      await advance(COALESCE_MS)                      // a request is in flight
      await emit(source, 'verdict.changed')
      await emit(source, 'hello')
      expect(reads()['/verdict']).toBe(2)             // at once, not after the window
      await advance(1_000)
      expect(reads()['/verdict']).toBe(2)
    })
  })

  it('invalidates everything on hello and on resync', async () => {
    const tab = mountTab()
    await advance(0)
    for (const type of ['hello', 'resync']) {
      tab.invalidate.mockClear()
      await emit(FakeEventSource.instances[0], type)
      expect(tab.invalidate.mock.calls, type).toEqual([ALL])
    }
  })

  it('reports lost after 35 s of silence when the server does not answer', async () => {
    expect(HEARTBEAT_TIMEOUT_MS).toBe(35_000)
    const tab = mountTab()
    await advance(0)
    const source = FakeEventSource.instances[0]
    await emit(source, 'hello')
    await advance(20_000)
    await emit(source, 'heartbeat')        // a heartbeat restarts the count
    await advance(HEARTBEAT_TIMEOUT_MS - 1)
    expect(tab.state()).toBe('live')
    await advance(1)
    expect(tab.state()).toBe('lost')
  })

  it('refetches everything on the next event after being lost, and reports live', async () => {
    const tab = mountTab()
    await advance(0)
    const source = FakeEventSource.instances[0]
    await advance(HEARTBEAT_TIMEOUT_MS)
    expect(tab.state()).toBe('lost')
    tab.invalidate.mockClear()
    await emit(source, 'heartbeat')
    expect(tab.state()).toBe('live')
    expect(tab.invalidate.mock.calls).toEqual([ALL])
    // The count starts again: the tab can be lost a second time.
    await advance(HEARTBEAT_TIMEOUT_MS)
    expect(tab.state()).toBe('lost')
  })

  it('probes at once when the wall clock passed 35 s of silence that the timers did not count (system sleep)', async () => {
    for (const wake of ['online', 'pageshow', 'tick'] as const) {
      const tab = mountTab()
      await advance(0)
      await emit(FakeEventSource.instances.at(-1) as FakeEventSource, 'hello')
      await advance(1_000)
      expect(probes()).toBe(0)
      // Asleep for an hour: the clock moves, no timer fires.
      vi.setSystemTime(Date.now() + 60 * 60_000)
      if (wake === 'tick') await advance(WALL_CHECK_MS)
      else await act(async () => {
        window.dispatchEvent(new Event(wake))
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(probes(), wake).toBe(1)
      expect(tab.state(), wake).toBe('lost')
      tab.view.unmount()
      fetchMock.mockClear()
    }
  })

  it('sends no probe from the wall-clock check while events arrive', async () => {
    const tab = mountTab()
    await advance(0)
    const source = FakeEventSource.instances[0]
    for (let i = 0; i < 6; i++) {
      await emit(source, 'heartbeat')
      await advance(15_000)
    }
    await act(async () => {
      window.dispatchEvent(new Event('online'))
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(probes()).toBe(0)
    expect(tab.state()).toBe('live')
  })

  it('refetches everything when the tab becomes visible again', async () => {
    const tab = mountTab()
    await advance(0)
    tab.invalidate.mockClear()
    act(() => setVisibility('hidden'))
    expect(tab.invalidate).not.toHaveBeenCalled()
    act(() => setVisibility('visible'))
    expect(tab.invalidate.mock.calls).toEqual([ALL])
  })

  it('in polling mode is polling and refetches every 10 s while the server answers', async () => {
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    stubServer()
    health = 'up'
    const tab = mountTab(<RunStatusUser />)
    await advance(0)
    expect(tab.state()).toBe('polling')
    expect(probes()).toBe(1)
    expect(allCount(tab.invalidate)).toBe(1)
    await advance(POLL_INTERVAL_MS)
    expect(probes()).toBe(2)
    expect(allCount(tab.invalidate)).toBe(2)
    expect(calls('/api/v1/run/status')).toBe(3)       // the first load and one per probe
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('in polling mode is lost while the server does not answer', async () => {
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    stubServer()
    const tab = mountTab()
    await advance(0)
    expect(tab.state()).toBe('lost')
    await advance(POLL_INTERVAL_MS * 2)
    expect(probes()).toBe(3)
    expect(allCount(tab.invalidate)).toBe(0)
    health = 'up'
    await advance(POLL_INTERVAL_MS)
    expect(tab.state()).toBe('polling')
  })

  it('does not probe or refetch on a timer while events arrive', async () => {
    health = 'up'
    mountTab(<RunStatusUser />)
    await advance(0)
    const source = FakeEventSource.instances[0]
    for (let i = 0; i < 4; i++) {
      await advance(15_000)
      await emit(source, 'heartbeat')
    }
    expect(probes()).toBe(0)
    expect(calls('/api/v1/run/status')).toBe(1)
  })

  it('hands the stream to the next tab when the holder closes, without leaving a tab lost', async () => {
    const a = mountTab()
    const b = mountTab()
    const c = mountTab()
    await advance(0)
    expect(FakeEventSource.instances).toHaveLength(1)
    const first = FakeEventSource.instances[0]
    await emit(first, 'hello')
    await advance(30_000)
    await emit(first, 'heartbeat')

    // The holder's tab closes: its stream and its lock go with it.
    b.invalidate.mockClear()
    c.invalidate.mockClear()
    a.view.unmount()
    await advance(0)
    expect(first.readyState).toBe(FakeEventSource.CLOSED)
    expect(FakeEventSource.open()).toHaveLength(1)
    expect(fakes.locks.pending(STREAM_NAME)).toBe(2)

    // The new holder connects after a gap longer than the silence limit.
    await advance(HEARTBEAT_TIMEOUT_MS)
    expect(b.state()).toBe('lost')
    expect(c.state()).toBe('lost')
    const second = FakeEventSource.open()[0]
    await emit(second, 'hello')
    expect(b.state()).toBe('live')
    expect(c.state()).toBe('live')
    expect(b.invalidate.mock.calls).toEqual([ALL])
    expect(c.invalidate.mock.calls).toEqual([ALL])

    // A short gap: hello alone refetches everything, and the tabs stay live.
    b.invalidate.mockClear()
    c.invalidate.mockClear()
    b.view.unmount()
    await advance(0)
    const third = FakeEventSource.open()[0]
    expect(third).not.toBe(second)
    await advance(1_000)
    await emit(third, 'hello')
    expect(c.state()).toBe('live')
    expect(c.invalidate.mock.calls).toEqual([ALL])
    await advance(HEARTBEAT_TIMEOUT_MS - 1)
    expect(c.state()).toBe('live')
  })

  it('opens the stream once under StrictMode', async () => {
    const client = new QueryClient()
    render(<StrictMode>{tree(client)}</StrictMode>)
    await advance(0)
    expect(FakeEventSource.open()).toHaveLength(1)
    expect(fakes.locks.pending(STREAM_NAME)).toBe(1)
  })

  it('mounting, unmounting and mounting again leaves one stream and one lock request', async () => {
    const first = mountTab()
    await advance(0)
    first.view.unmount()
    const second = mountTab()
    await advance(0)
    expect(FakeEventSource.open()).toHaveLength(1)
    expect(fakes.locks.pending(STREAM_NAME)).toBe(1)
    await emit(FakeEventSource.open()[0], 'hello')
    expect(second.state()).toBe('live')
    expect(second.invalidate.mock.calls).toEqual([ALL])
  })

  it('returns to live and refetches everything once when a reopened source delivers hello', async () => {
    const holder = mountTab()
    const listener = mountTab()
    await advance(0)
    const first = FakeEventSource.instances[0]
    await emit(first, 'hello')
    act(() => first.fail(true))
    await advance(HEARTBEAT_TIMEOUT_MS)               // 35 s: reopened at 10, 20 and 30 s
    expect(holder.state()).toBe('lost')
    expect(listener.state()).toBe('lost')
    for (const s of FakeEventSource.instances.slice(1, -1)) act(() => s.fail(true))
    expect(FakeEventSource.open()).toHaveLength(1)

    holder.invalidate.mockClear()
    listener.invalidate.mockClear()
    await advance(POLL_INTERVAL_MS)
    const reopened = FakeEventSource.open()[0]
    expect(reopened).not.toBe(first)
    await emit(reopened, 'hello')
    for (const tab of [holder, listener]) {
      expect(tab.state()).toBe('live')
      expect(tab.invalidate.mock.calls).toEqual([ALL])
    }
    expect(FakeEventSource.open()).toHaveLength(1)
  })

  describe('without a stream (the lock is held by a Dash tab whose stream died)', () => {
    let dash: FakeBroadcastChannel
    beforeEach(() => {
      // sse_client.js keeps the lock and opens nothing once its stream ended for good.
      void fakes.locks.request(STREAM_NAME, () => new Promise(() => {}))
      dash = new FakeBroadcastChannel(STREAM_NAME)
    })

    it('is polling and refetches everything every 10 s while the server answers', async () => {
      health = 'up'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS - 1)
      expect(probes()).toBe(0)
      await advance(1)
      expect(tab.state()).toBe('polling')
      expect(probes()).toBe(1)
      expect(fetchMock.mock.calls[0][1]).toMatchObject({ cache: 'no-store' })
      expect(allCount(tab.invalidate)).toBe(1)
      await advance(POLL_INTERVAL_MS)
      expect(allCount(tab.invalidate)).toBe(2)
      await advance(POLL_INTERVAL_MS)
      expect(allCount(tab.invalidate)).toBe(3)
      expect(tab.state()).toBe('polling')
    })

    it('is lost and refetches nothing while the server does not answer', async () => {
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(tab.state()).toBe('lost')
      await advance(POLL_INTERVAL_MS * 3)
      expect(probes()).toBe(4)
      expect(tab.invalidate).not.toHaveBeenCalled()
      expect(tab.state()).toBe('lost')
    })

    it('goes from lost to polling when a probe succeeds', async () => {
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(tab.state()).toBe('lost')
      health = 'up'
      await advance(POLL_INTERVAL_MS)
      expect(tab.state()).toBe('polling')
      expect(allCount(tab.invalidate)).toBe(1)
    })

    it('goes from polling to live on a stream event, refetches everything once and stops probing', async () => {
      health = 'up'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(tab.state()).toBe('polling')
      tab.invalidate.mockClear()
      const before = probes()
      await act(async () => {
        dash.postMessage('hello')
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.state()).toBe('live')
      expect(tab.invalidate.mock.calls).toEqual([ALL])     // once, not twice for a hello
      await advance(HEARTBEAT_TIMEOUT_MS - 1)
      expect(probes()).toBe(before)
      expect(tab.state()).toBe('live')
    })

    it('abandons a probe still unanswered at the next tick, reports lost and probes again at once', async () => {
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(probes()).toBe(1)
      await advance(POLL_INTERVAL_MS)
      expect(signals[0].aborted).toBe(true)
      expect(tab.state()).toBe('lost')
      expect(probes()).toBe(2)
      expect(liveProbes()).toBe(1)                  // never two at once
      health = 'up'
      await advance(POLL_INTERVAL_MS)
      expect(signals[1].aborted).toBe(true)
      expect(probes()).toBe(3)
      expect(tab.state()).toBe('polling')
    })

    it('a probe hung in an earlier round does not hold up the next one', async () => {
      // The reviewer's sequence: a probe hangs, an event arrives, the stream goes silent again.
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      await act(async () => {
        dash.postMessage('heartbeat')
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.state()).toBe('live')
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(probes()).toBe(2)                      // the new round probes at once
      await advance(POLL_INTERVAL_MS)
      expect(tab.state()).toBe('lost')              // within one interval of the second silence
      health = 'up'
      await advance(POLL_INTERVAL_MS)
      expect(tab.state()).toBe('polling')
    })

    it('a stream event aborts the probe in flight', async () => {
      health = 'hang'
      mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(signals[0].aborted).toBe(false)
      await act(async () => {
        dash.postMessage('heartbeat')
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(signals[0].aborted).toBe(true)
      expect(liveProbes()).toBe(0)
    })

    it("an aborted probe's rejection changes no state and logs nothing", async () => {
      const logged = [vi.spyOn(console, 'error'), vi.spyOn(console, 'warn'), vi.spyOn(console, 'log')]
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      await act(async () => {
        dash.postMessage('heartbeat')
        await vi.advanceTimersByTimeAsync(0)
      })
      tab.invalidate.mockClear()
      await advance(1_000)
      expect(tab.state()).toBe('live')
      expect(tab.invalidate).not.toHaveBeenCalled()
      for (const spy of logged) expect(spy).not.toHaveBeenCalled()
    })

    it('does not restart a slow refetch on each successful probe', async () => {
      health = 'up'
      mountTab(<RunStatusUser />)
      await advance(0)
      expect(calls('/api/v1/run/status')).toBe(1)
      // With data in hand, TanStack Query would cancel a refetch in flight and start another.
      slowRunStatus = true
      await advance(HEARTBEAT_TIMEOUT_MS + POLL_INTERVAL_MS * 3)
      expect(probes()).toBe(4)
      expect(calls('/api/v1/run/status')).toBe(2)   // one refetch, left to finish
    })

    it('ignores a probe result that arrives after a stream event', async () => {
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      await act(async () => {
        dash.postMessage('heartbeat')
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.state()).toBe('live')
      tab.invalidate.mockClear()
      await act(async () => {
        hung[0](false)
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.state()).toBe('live')
      expect(tab.invalidate).not.toHaveBeenCalled()
    })

    it('ignores a probe result that arrives after unmount, and leaves no timer', async () => {
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      tab.view.unmount()
      expect(vi.getTimerCount()).toBe(0)
      expect(signals[0].aborted).toBe(true)
      tab.invalidate.mockClear()
      await act(async () => {
        hung[0](true)
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.invalidate).not.toHaveBeenCalled()
    })
  })
})

describe('FixedConnectionProvider', () => {
  afterEach(() => uninstallStreamFakes())

  it('supplies the state and contact time given, and opens no stream, takes no lock and sends no request', async () => {
    const fakes = installStreamFakes()
    const request = vi.spyOn(fakes.locks, 'request')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    function Both() {
      return <span data-testid="both">{`${useConnection()} ${String(useLastContact())}`}</span>
    }
    const view = render(
      <QueryClientProvider client={new QueryClient()}>
        <FixedConnectionProvider connection="lost" lastContact={1234}>
          <Both />
        </FixedConnectionProvider>
      </QueryClientProvider>,
    )
    await act(async () => {})
    expect(within(view.container).getByTestId('both').textContent).toBe('lost 1234')
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(FakeBroadcastChannel.instances).toHaveLength(0)
    expect(request).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
