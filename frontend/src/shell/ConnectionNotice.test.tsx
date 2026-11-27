import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { useVerdict } from '../api/queries'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConnectionNotice } from './ConnectionNotice'

const LOST = 'Connection to the server lost'
const POLLING = 'Refreshing every 10 s'

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

describe('ConnectionNotice', () => {
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('is absent when live, says "Connection to the server lost" when lost, and "Refreshing every 10 s" when polling', async () => {
    installStreamFakes()
    const live = await renderWithData(<ConnectionNotice />)
    expect(screen.queryByText(LOST, { exact: false })).toBeNull()
    expect(screen.queryByText(POLLING)).toBeNull()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()     // present, so a later change is announced
    live.unmount()
    uninstallStreamFakes()

    installStreamFakes({ sharing: false })
    const polling = await renderWithData(<ConnectionNotice />, { answers: { '/health': () => Response.json({ status: 'ok' }) } })
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(POLLING)
    expect(screen.getByRole('status')).not.toHaveTextContent('last received')     // polling: data is current
    polling.unmount()
    uninstallStreamFakes()

    installStreamFakes({ sharing: false })
    await renderWithData(<ConnectionNotice />, { answers: {} })
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(LOST)
  })

  it('states the time of the last successful fetch when lost, in local 24-hour time', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(new Date(2026, 10, 27, 14, 5, 9))
    installStreamFakes({ sharing: false })
    let healthy = true
    await renderWithData(<ConnectionNotice />, {
      seed: { verdict: fixture('verdict', 'screening') },
      answers: {
        '/health': () => (healthy ? Response.json({ status: 'ok' }) : new Response('no', { status: 503 })),
        '/verdict': () => Response.json(fixture('verdict', 'screening')),
      },
    })
    await advance(0)
    expect(screen.getByRole('status')).toHaveTextContent(POLLING)
    // The probe succeeded and the refetch it caused landed at 14:05:09; the
    // next probe, ten seconds later, fails.
    healthy = false
    await advance(10_000)
    expect(screen.getByRole('status')).toHaveTextContent(
      'Connection to the server lost. Everything shown is as last received at 14:05:09.')
  })

  it('counts a stream event as data received', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(new Date(2026, 10, 27, 9, 0, 0))
    const { sources } = installStreamFakes()
    await renderWithData(<ConnectionNotice />, { seed: { verdict: fixture('verdict', 'screening') }, answers: {} })
    await act(async () => flushMicrotasks())
    vi.setSystemTime(new Date(2026, 10, 27, 9, 3, 7))
    await act(async () => sources.open()[0].emit('heartbeat'))
    await advance(35_000)                         // silence, then a probe that fails
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent('as last received at 09:03:07.')
  })

  describe('after events were missed', () => {
    function VerdictUser() {
      useVerdict()
      return null
    }

    // Data at 09:00:00, a heartbeat while live at 09:00:10, 35 s of silence and
    // a failed probe (lost), then an event at 09:01:30 that starts a refetch.
    async function gapThenEvent(verdictAnswer: () => Response) {
      vi.useFakeTimers({ shouldAdvanceTime: false })
      vi.setSystemTime(new Date(2026, 10, 27, 9, 0, 0))
      const { sources } = installStreamFakes()
      await renderWithData(<><ConnectionNotice /><VerdictUser /></>, {
        seed: { verdict: fixture('verdict', 'screening') },
        answers: { '/verdict': verdictAnswer },
      })
      await act(async () => flushMicrotasks())
      await advance(10_000)
      await act(async () => sources.open()[0].emit('heartbeat'))
      await advance(35_000)
      await act(async () => flushMicrotasks())
      expect(screen.getByRole('status')).toHaveTextContent('as last received at 09:00:10.')
      await advance(45_000)                                     // 09:01:30
      await act(async () => sources.open()[0].emit('hello'))
      await advance(5_000)                                      // the refetch and its retries
      await advance(40_000)                                     // silence again, a failed probe
      await act(async () => flushMicrotasks())
    }

    it('does not take the time of the first event after a gap when its refetch fails', async () => {
      await gapThenEvent(() => new Response('no', { status: 500 }))
      expect(screen.getByRole('status')).toHaveTextContent('as last received at 09:00:10.')
    })

    it('takes the time of the refetch that event caused when it succeeds', async () => {
      await gapThenEvent(() => Response.json(fixture('verdict', 'screening')))
      expect(screen.getByRole('status')).toHaveTextContent('as last received at 09:01:30.')
    })
  })
})
