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
import { ConnectionProvider, HEARTBEAT_TIMEOUT_MS, POLL_INTERVAL_MS, useConnection } from './connection'
import { EVENT_TYPES, INVALIDATES, STREAM_NAME } from './events'
import { useRunStatus } from './queries'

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
// waits until the test settles it ('hang'); every other route answers.
type Health = 'up' | 'down' | 'hang'
let health: Health
let hung: Array<(answered: boolean) => void>
let fetchMock: ReturnType<typeof vi.fn>

function stubServer() {
  health = 'down'
  hung = []
  fetchMock = vi.fn(async (url: string) => {
    if (url !== HEALTH_URL) return Response.json(fixture('run_status', 'standby'))
    if (health === 'up') return Response.json(HEALTH)
    if (health === 'down') throw new TypeError('Failed to fetch')
    return new Promise<Response>((resolve, reject) => {
      hung.push((answered) => (answered ? resolve(Response.json(HEALTH)) : reject(new TypeError('Failed to fetch'))))
    })
  })
  vi.stubGlobal('fetch', fetchMock)
}

const calls = (url: string) => fetchMock.mock.calls.filter((c) => c[0] === url).length
const probes = () => calls(HEALTH_URL)
const allCount = (spy: ReturnType<typeof mountTab>['invalidate']) =>
  spy.mock.calls.filter((c) => c.length === 0).length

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
      const expected = mapped === 'all' ? [ALL] : mapped.map((queryKey) => [{ queryKey }])
      expect(tab.invalidate.mock.calls, type).toEqual(expected)
    }
    expect(INVALIDATES.heartbeat).toEqual([])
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

    it('starts no second probe while one is in flight, and calls an unanswered probe lost', async () => {
      health = 'hang'
      const tab = mountTab()
      await advance(HEARTBEAT_TIMEOUT_MS)
      expect(probes()).toBe(1)
      await advance(POLL_INTERVAL_MS * 3)
      expect(probes()).toBe(1)
      expect(tab.state()).toBe('lost')
      // A late answer to the probe of this round still counts.
      await act(async () => {
        hung[0](true)
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.state()).toBe('polling')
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
      tab.invalidate.mockClear()
      await act(async () => {
        hung[0](true)
        await vi.advanceTimersByTimeAsync(0)
      })
      expect(tab.invalidate).not.toHaveBeenCalled()
    })
  })
})
