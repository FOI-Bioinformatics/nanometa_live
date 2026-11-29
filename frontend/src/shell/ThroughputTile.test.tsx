import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ShellThroughput, ThroughputTile } from './ThroughputTile'

const tile = () => document.querySelector('[data-throughput]') as HTMLElement
const squash = (s: string | null) => (s ?? '').replace(/\s+/g, ' ').trim()

describe('ThroughputTile', () => {
  it("the throughput tile shows the API's state and text", () => {
    for (const name of ['standby', 'throughput_normal']) {
      const t = fixture('run_status', name).throughput
      const { unmount } = renderWithProviders(<ThroughputTile throughput={t} serverNow={null} />)
      expect(tile().getAttribute('data-throughput'), name).toBe(t.state)
      expect(squash(tile().textContent), name).toBe(t.text)
      expect(['neutral', 'info']).toContain(tile().getAttribute('data-tone'))
      unmount()
    }
    const stalled = fixture('run_status', 'throughput_stalled').throughput
    expect(stalled.state).toBe('stalled')
    const { unmount } = renderWithProviders(
      <ThroughputTile throughput={stalled} serverNow={(stalled.last_data_at as number) + (stalled.last_data_age_s as number)} />)
    expect(tile().getAttribute('data-throughput')).toBe('stalled')
    expect(tile().getAttribute('data-tone')).toBe('caution')
    // Aged to the moment the server wrote it, the tile reads exactly the API's text.
    expect(squash(tile().textContent)).toBe(stalled.text)
    expect(stalled.text).toBe(`Throughput stalled ${stalled.reads_text} last data 3m12s`)
    unmount()
    // Without the server's clock the tile shows the age as it was sent.
    renderWithProviders(<ThroughputTile throughput={stalled} serverNow={null} />)
    expect(squash(tile().textContent)).toBe(stalled.text)
  })

  it("ages a stall with Python's stall-age rule as time passes, with no request", () => {
    const stalled = fixture('run_status', 'throughput_stalled').throughput
    const at = stalled.last_data_at as number
    const { rerender } = renderWithProviders(<ThroughputTile throughput={stalled} serverNow={at + 192} />)
    expect(tile()).toHaveTextContent(/last data 3m12s$/)
    rerender(<ThroughputTile throughput={stalled} serverNow={at + 3700} />)
    expect(tile()).toHaveTextContent(/last data 61m40s$/)
  })
})

describe('ShellThroughput', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('reads the tile from the run status and is named for assistive technology', async () => {
    const body = fixture('run_status', 'throughput_normal')
    await renderWithData(<ShellThroughput />, { seed: { runStatus: body } })
    expect(screen.getByRole('group', { name: 'Throughput' })).toHaveTextContent(body.throughput.reads_text)
  })
})
