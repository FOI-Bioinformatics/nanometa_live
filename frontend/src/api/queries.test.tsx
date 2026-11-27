import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConnectionProvider } from './connection'
import { keys, useAlertSamples, useRunStatus } from './queries'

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
    expect(observer?.options.retry).toBe(2)
    expect(observer?.options.refetchOnWindowFocus).toBe(false)
    expect(observer?.options.refetchInterval).toBeUndefined()   // the provider drives refetches
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/run/status', expect.anything())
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
})
