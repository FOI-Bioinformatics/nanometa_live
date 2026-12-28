import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { useVerdict } from '../api/queries'
import { DashboardVerdict } from '../dashboard/VerdictBanner'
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
    expect(screen.getByRole('status')).not.toHaveTextContent('Last contact')     // polling: data is current
    polling.unmount()
    uninstallStreamFakes()

    installStreamFakes({ sharing: false })
    await renderWithData(<ConnectionNotice />, { answers: {} })
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(
      /^Connection to the server lost\. No contact with the server yet\.$/)
  })

  it('states the time of the last contact when lost, in local 24-hour time', async () => {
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
    // The probe was answered at 14:05:09; the next probe, ten seconds later, fails.
    healthy = false
    await advance(10_000)
    expect(screen.getByRole('status')).toHaveTextContent(
      /^Connection to the server lost\. Last contact at 14:05:09\.$/)
  })

  it('counts a stream event as contact', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(new Date(2026, 10, 27, 9, 0, 0))
    const { sources } = installStreamFakes()
    await renderWithData(<ConnectionNotice />, { seed: { verdict: fixture('verdict', 'screening') }, answers: {} })
    await act(async () => flushMicrotasks())
    vi.setSystemTime(new Date(2026, 10, 27, 9, 3, 7))
    await act(async () => sources.open()[0].emit('heartbeat'))
    await advance(35_000)                         // silence, then a probe that fails
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent('Last contact at 09:03:07.')
  })

  it('counts an answered health probe as contact when every data request fails', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(new Date(2026, 10, 27, 11, 0, 0))
    installStreamFakes({ sharing: false })
    let healthy = true
    function VerdictUser() {
      useVerdict()
      return null
    }
    await renderWithData(<><ConnectionNotice /><VerdictUser /></>, {
      answers: {
        '/health': () => (healthy ? Response.json({ status: 'ok' }) : new Response('no', { status: 503 })),
        '/verdict': () => new Response('no', { status: 500 }),
      },
    })
    await advance(0)                              // 11:00:00: the probe is answered
    vi.setSystemTime(new Date(2026, 10, 27, 11, 0, 5))
    healthy = false
    await advance(10_000)                         // the next probe fails
    expect(screen.getByRole('status')).toHaveTextContent(
      /^Connection to the server lost\. Last contact at 11:00:00\.$/)
  })

  it('gives the last contact in the notice and the time the verdict on screen was received in its mark', async () => {
    // The verdict on screen arrived at 09:00:00. At 09:05:00 the server says
    // it changed and then dies, so the refetch fails: the notice gives the
    // contact at 09:05:00, and the banner's mark the earlier 09:00:00, the
    // time of what is shown.
    vi.useFakeTimers({ shouldAdvanceTime: false })
    vi.setSystemTime(new Date(2026, 10, 27, 9, 0, 0))
    const { sources } = installStreamFakes()
    await renderWithData(<><ConnectionNotice /><DashboardVerdict /></>, {
      seed: { verdict: fixture('verdict', 'all_clear') },
      answers: { '/verdict': () => new Response('no', { status: 500 }) },
    })
    await act(async () => flushMicrotasks())
    vi.setSystemTime(new Date(2026, 10, 27, 9, 5, 0))
    await act(async () => sources.open()[0].emit('verdict.changed'))
    await advance(5_000)                          // the refetch and its retries fail
    const mark = () => document.querySelector('.nm-verdict [data-stale-mark]') as HTMLElement
    expect(mark()).toHaveTextContent(/^Not current, received 09:00:00$/)
    await advance(40_000)                         // silence, a failed probe
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(
      /^Connection to the server lost\. Last contact at 09:05:00\.$/)
    expect(mark()).toHaveTextContent(/^Not current, received 09:00:00$/)
  })

  it('takes the time of the first event after a gap, whether or not its refetch succeeds', async () => {
    function VerdictUser() {
      useVerdict()
      return null
    }
    for (const verdictAnswer of [() => new Response('no', { status: 500 }),
      () => Response.json(fixture('verdict', 'screening'))]) {
      // Data at 09:00:00, a heartbeat while live at 09:00:10, 35 s of silence
      // and a failed probe (lost), then an event at 09:01:30.
      vi.useFakeTimers({ shouldAdvanceTime: false })
      vi.setSystemTime(new Date(2026, 10, 27, 9, 0, 0))
      const { sources } = installStreamFakes()
      const view = await renderWithData(<><ConnectionNotice /><VerdictUser /></>, {
        seed: { verdict: fixture('verdict', 'screening') },
        answers: { '/verdict': verdictAnswer },
      })
      await act(async () => flushMicrotasks())
      await advance(10_000)
      await act(async () => sources.open()[0].emit('heartbeat'))
      await advance(35_000)
      await act(async () => flushMicrotasks())
      expect(screen.getByRole('status')).toHaveTextContent('Last contact at 09:00:10.')
      await advance(45_000)                                     // 09:01:30
      await act(async () => sources.open()[0].emit('hello'))
      await advance(5_000)                                      // the refetch and its retries
      await advance(40_000)                                     // silence again, a failed probe
      await act(async () => flushMicrotasks())
      expect(screen.getByRole('status')).toHaveTextContent('Last contact at 09:01:30.')
      view.unmount()
      vi.useRealTimers()
      uninstallStreamFakes()
    }
  })
})
