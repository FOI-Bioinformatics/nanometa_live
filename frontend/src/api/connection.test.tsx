import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, within } from '@testing-library/react'
import { StrictMode, type ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import {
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

describe('ConnectionProvider', () => {
  let fakes: StreamFakes
  beforeEach(() => {
    vi.useFakeTimers()
    fakes = installStreamFakes()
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

  it('reports lost after 35 s of silence', async () => {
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

  it('polls every 10 s in polling mode and never reports lost', async () => {
    expect(POLL_INTERVAL_MS).toBe(10_000)
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    const fetchMock = vi.fn(async () => Response.json(fixture('run_status', 'standby')))
    vi.stubGlobal('fetch', fetchMock)
    const tab = mountTab(<RunStatusUser />)
    await advance(0)
    expect(tab.state()).toBe('polling')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await advance(POLL_INTERVAL_MS)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    await advance(POLL_INTERVAL_MS)
    expect(fetchMock).toHaveBeenCalledTimes(3)
    await advance(HEARTBEAT_TIMEOUT_MS * 3)
    expect(tab.state()).toBe('polling')
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('does not poll in shared mode', async () => {
    const fetchMock = vi.fn(async () => Response.json(fixture('run_status', 'standby')))
    vi.stubGlobal('fetch', fetchMock)
    mountTab(<RunStatusUser />)
    await advance(0)
    const source = FakeEventSource.instances[0]
    for (let i = 0; i < 4; i++) {
      await advance(15_000)
      await emit(source, 'heartbeat')
    }
    expect(fetchMock).toHaveBeenCalledTimes(1)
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
})
