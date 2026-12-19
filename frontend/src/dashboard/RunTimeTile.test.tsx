import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { RunStatusResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardRunTime, RunTimeTile } from './RunTimeTile'

type Run = RunStatusResponse['run']
const tile = () => screen.getByText('Run Time', { selector: '.nm-tile-label' }).closest('.nm-tile') as HTMLElement
const clockText = () => (tile().querySelector('.nm-tile-value') as HTMLElement).textContent

describe('RunTimeTile', () => {
  it("shows the live run's elapsed time on the server clock, a finished run's fixed time and the previous run's duration", () => {
    const running = fixture('run_status', 'running_batch').run
    const start = running.started_at as number
    const { rerender, unmount } = renderWithProviders(<RunTimeTile run={running} serverNow={start + 3725} />)
    expect(clockText()).toBe('01:02:05')
    expect(tile()).toHaveTextContent(running.run_state)
    rerender(<RunTimeTile run={running} serverNow={start + 3726} />)       // the clock runs with no request
    expect(clockText()).toBe('01:02:06')
    rerender(<RunTimeTile run={running} serverNow={null} />)               // no server clock: not known
    expect(clockText()).toBe('--:--:--')
    unmount()
    const ended: Run = { ...running, run_state: 'STOPPED', color: 'warning', ended_at: start + 91 }
    const done = renderWithProviders(<RunTimeTile run={ended} serverNow={start + 5000} />)
    expect(clockText()).toBe('00:01:31')
    done.unmount()
    const previous = fixture('run_status', 'viewing_previous_run').run
    const prev = renderWithProviders(<RunTimeTile run={previous} serverNow={start} />)
    expect(clockText()).toBe('01:12:00')
    expect(tile()).toHaveTextContent(previous.run_state)
    prev.unmount()
    renderWithProviders(<RunTimeTile run={fixture('run_status', 'standby').run} serverNow={start} />)
    expect(clockText()).toBe('00:00:00')                                    // no start: Dash's 00:00:00
  })

  it('draws the run state with the reserved colours kept: neither green nor red', () => {
    for (const name of ['running_batch', 'error', 'stopped_operator', 'standby', 'viewing_previous_run']) {
      const { unmount } = renderWithProviders(<RunTimeTile run={fixture('run_status', name).run} serverNow={0} />)
      const badge = tile().querySelector('[data-run-state]') as HTMLElement
      expect(badge.getAttribute('style'), name).not.toMatch(/--nm-tone-(ok|danger)-/)
      unmount()
    }
  })
})

describe('DashboardRunTime', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('reads the run from the run status', async () => {
    const body = fixture('run_status', 'viewing_previous_run')
    await renderWithData(<DashboardRunTime />, { seed: { runStatus: body } })
    expect(clockText()).toBe('01:12:00')
  })
})
