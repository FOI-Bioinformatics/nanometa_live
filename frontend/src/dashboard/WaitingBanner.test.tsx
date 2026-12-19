import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardWaiting, WaitingBanner } from './WaitingBanner'

describe('WaitingBanner', () => {
  it('the waiting banner shows the sentence only when the API sends one', () => {
    const waiting = fixture('dashboard', 'waiting_for_first_batch').view.waiting as string
    expect(waiting).toBeTruthy()
    const { unmount } = renderWithProviders(<WaitingBanner sentence={waiting} />)
    const banner = screen.getByRole('status')
    expect(banner).toHaveTextContent(waiting)
    expect(banner).toHaveTextContent('Typically 30 to 90 seconds; depends on input throughput and Kraken2 database load.')
    expect(banner.getAttribute('data-tone')).toBe('info')
    unmount()
    const quiet = fixture('dashboard', 'all_samples').view.waiting
    expect(quiet).toBeNull()
    const { container } = renderWithProviders(<div data-testid="host"><WaitingBanner sentence={quiet} /></div>)
    expect(screen.getByTestId('host')).toBeEmptyDOMElement()
    expect(container).not.toHaveTextContent('Typically')
  })
})

describe('WaitingBanner cut-off', () => {
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('drops the sentence at the cut-off by the server clock and states the elapsed time', () => {
    const sentence = fixture('dashboard', 'waiting_for_first_batch').view.waiting as string
    const start = 1_790_000_000
    const until = start + 600
    const { rerender } = renderWithProviders(
      <WaitingBanner sentence={sentence} until={until} startedAt={start} serverNow={start + 65} />)
    expect(screen.getByRole('status')).toHaveTextContent(sentence)
    expect(document.querySelector('.nm-waiting')).toHaveTextContent('elapsed: 1m 05s')
    rerender(<WaitingBanner sentence={sentence} until={until} startedAt={start} serverNow={until - 0.1} />)
    // The elapsed time is outside the live region: it changes every second.
    expect(document.querySelector('.nm-waiting')).toHaveTextContent('elapsed: 9m 59s')
    expect(screen.getByRole('status')).not.toHaveTextContent('elapsed')
    rerender(<WaitingBanner sentence={sentence} until={until} startedAt={start} serverNow={until} />)
    expect(screen.queryByRole('status')).toBeNull()
    expect(screen.queryByText(sentence)).toBeNull()
    // No start known: no elapsed text and no cut-off, as in the current interface.
    rerender(<WaitingBanner sentence={sentence} until={null} startedAt={null} serverNow={until + 1000} />)
    expect(screen.getByRole('status')).toHaveTextContent(sentence)
    expect(document.querySelector('.nm-waiting')).not.toHaveTextContent('elapsed')
  })

  it('the sentence disappears at the cut-off with no refetch', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
    const samples = fixture('samples', 'two')
    const run = fixture('run_status', 'running_batch')
    const view = fixture('dashboard', 'waiting_for_first_batch')
    const start = samples.server_time - 590
    const body = { ...view, view: { ...view.view, waiting_until: start + 600 } }
    const runBody = { ...run, run: { ...run.run, started_at: start } }
    const { client } = await renderWithData(<DashboardWaiting />, {
      seed: { samples, runStatus: runBody },
      answers: { '/dashboard': () => Response.json(body) },
    })
    await screen.findByText(view.view.waiting as string)
    const calls = (fetch as unknown as { mock: { calls: unknown[] } }).mock.calls.length
    await act(async () => { await vi.advanceTimersByTimeAsync(11_000) })
    expect(screen.queryByText(view.view.waiting as string)).toBeNull()
    expect((fetch as unknown as { mock: { calls: unknown[] } }).mock.calls.length).toBe(calls)
    expect(client).toBeTruthy()
  })
})
