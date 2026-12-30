import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { toneStyle } from '../theme/tone'
import { FreshnessRow } from './FreshnessRow'

// Each pill asks for its tone once when it is drawn, so the calls count the pills drawn.
vi.mock('../theme/tone', async (original) => {
  const tone = await original<typeof import('../theme/tone')>()
  return { ...tone, toneStyle: vi.fn(tone.toneStyle) }
})

const two = fixture('samples', 'two')
const NOW = new Date(2026, 10, 28, 9, 0, 0).getTime()

describe('FreshnessRow', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(NOW)
  })
  afterEach(() => vi.useRealTimers())

  const show = (samples = two.samples, extra: Partial<{ serverTime: number }> = {}) =>
    renderWithProviders(<FreshnessRow samples={samples} serverTime={extra.serverTime ?? two.server_time} receivedAt={NOW} />)

  it('shows nothing for fewer than two samples', () => {
    const { container } = show(two.samples.slice(0, 1))
    expect(container.querySelector('.nm-org-freshness')).toBeNull()
    expect(container.querySelector('.nm-org-fresh-sample')).toBeNull()
    expect(screen.queryByRole('group')).toBeNull()
    expect(screen.queryByText(/since last data/)).toBeNull()
  })

  it("labels each sample's age from last_data_at and server_time with the shared rule", () => {
    show()
    // barcode01: 5 s old; barcode02: 90 s old.
    expect(screen.getByText('barcode01: 5s since last data, recent')).toBeInTheDocument()
    expect(screen.getByText('barcode02: 1m since last data, ageing')).toBeInTheDocument()
    expect(screen.getByText('5s')).toHaveAttribute('data-band', 'fresh')
    expect(screen.getByText('1m')).toHaveAttribute('data-band', 'ageing')
  })

  it('an unknown age reads -- and carries the unknown band', () => {
    const samples = [{ ...two.samples[0], last_data_at: null }, two.samples[1]]
    show(samples)
    expect(screen.getByText('--')).toHaveAttribute('data-band', 'unknown')
    expect(screen.getByText('barcode01: -- since last data, age unknown')).toBeInTheDocument()
  })

  it('an old age is told by its band and a word, not by colour alone', () => {
    show([{ ...two.samples[0], last_data_at: two.server_time - 400 }, two.samples[1]])
    const pill = screen.getByText('6m')
    expect(pill).toHaveAttribute('data-band', 'old')
    // The band is in the text a screen reader reads, not only in an attribute.
    expect(screen.getByText('barcode01: 6m since last data, old')).toBeInTheDocument()
    expect(screen.getByText('barcode02: 1m since last data, ageing')).toBeInTheDocument()
  })

  it('above twelve samples counts them by age and shows the pills on demand', () => {
    const many = Array.from({ length: 96 }, (_, i) => ({ ...two.samples[0], name: `b${i}`, display_name: `b${i}`,
      last_data_at: i < 90 ? two.server_time - 5 : i < 95 ? two.server_time - 400 : null }))
    const { container } = show(many)
    expect(screen.getByText(/Last data by sample: 90 recent, 5 old, 1 age unknown/)).toBeInTheDocument()
    expect(container.querySelectorAll('.nm-org-fresh-sample')).toHaveLength(0)
    const button = screen.getByRole('button', { name: 'Show all 96 samples' })
    expect(button).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(button)
    expect(container.querySelectorAll('.nm-org-fresh-sample')).toHaveLength(96)
    fireEvent.click(screen.getByRole('button', { name: 'Hide samples' }))
    expect(container.querySelectorAll('.nm-org-fresh-sample')).toHaveLength(0)
  })

  it('a tick of the clock draws only the pills whose label changes', () => {
    // Four samples count seconds; the other 92 are minutes or hours old, or of unknown age.
    const many = Array.from({ length: 96 }, (_, i) => ({ ...two.samples[0], name: `b${i}`, display_name: `b${i}`,
      last_data_at: i < 4 ? two.server_time - 5 : i < 50 ? two.server_time - 130 : i < 90 ? two.server_time - 9_000 : null }))
    show(many)
    fireEvent.click(screen.getByRole('button', { name: 'Show all 96 samples' }))
    expect(screen.getAllByText('5s')).toHaveLength(4)
    vi.mocked(toneStyle).mockClear()
    for (let i = 0; i < 5; i++) act(() => { vi.advanceTimersByTime(1_000) })
    expect(screen.getAllByText('10s')).toHaveLength(4)
    expect(vi.mocked(toneStyle).mock.calls).toHaveLength(4 * 5)
  })

  it('ages advance with the clock without a request', () => {
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    show()
    expect(screen.getByText('5s')).toBeInTheDocument()
    act(() => { vi.advanceTimersByTime(10_000) })
    expect(screen.getByText('15s')).toBeInTheDocument()
    expect(screen.getByText('1m')).toBeInTheDocument()       // barcode02: 100 s
    act(() => { vi.advanceTimersByTime(50_000) })
    // barcode01 is now 65 s old, barcode02 150 s.
    expect(screen.getByText('1m')).toHaveAttribute('data-band', 'ageing')
    expect(screen.getByText('2m')).toHaveAttribute('data-band', 'ageing')
    expect(fetchMock).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
  })
})
