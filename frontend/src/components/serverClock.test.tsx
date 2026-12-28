import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { keys } from '../api/queries'
import { fixture } from '../test/fixtures'
import { useServerNow } from './serverClock'

function Probe() {
  const now = useServerNow()
  return <span data-testid="now">{now === null ? 'null' : String(now)}</span>
}

const NOW_MS = 1_800_000_000_000          // this computer's clock, 2027

function mount(answers: { samplesAt?: number; samplesServer?: number; runAt?: number; runServer?: number }) {
  const client = new QueryClient()
  if (answers.samplesAt !== undefined) {
    client.setQueryData(keys.samples, { ...fixture('samples', 'two'), server_time: answers.samplesServer as number },
      { updatedAt: answers.samplesAt })
  }
  if (answers.runAt !== undefined) {
    client.setQueryData(keys.runStatus, { ...fixture('run_status', 'running_batch'), server_time: answers.runServer as number },
      { updatedAt: answers.runAt })
  }
  render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>)
  return Number(screen.getByTestId('now').textContent)
}

describe('useServerNow', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(NOW_MS)
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))      // nothing is fetched
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('has a server clock from the run status alone, before the sample list answers', () => {
    // Received 4 s ago with the server at 1000: the server is now at 1004.
    expect(mount({ runAt: NOW_MS - 4000, runServer: 1000 })).toBe(1004)
  })

  it('takes the newest server time when the sample list answered last', () => {
    expect(mount({ runAt: NOW_MS - 10_000, runServer: 1000, samplesAt: NOW_MS - 2000, samplesServer: 1009 })).toBe(1011)
  })

  it('takes the newest server time when the run status answered last', () => {
    expect(mount({ samplesAt: NOW_MS - 10_000, samplesServer: 1000, runAt: NOW_MS - 2000, runServer: 1009 })).toBe(1011)
  })

  it('is null before either answers', () => {
    const client = new QueryClient()
    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>)
    expect(screen.getByTestId('now').textContent).toBe('null')
  })
})
