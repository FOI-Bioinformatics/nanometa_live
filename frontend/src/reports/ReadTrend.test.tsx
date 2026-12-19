import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { ReadTrend } from './ReadTrend'

const performanceOf = (name: string) => {
  const p = fixture('reports', name).view?.performance
  if (!p) throw new Error(`reports.${name} has no performance`)
  return p
}

const openTable = async () => {
  await userEvent.click(screen.getByRole('button', { name: 'The reads of each batch, as a table' }))
  return screen.getByRole('table')
}

describe('ReadTrend', () => {
  it('the read trend has its numbers in an accessible table', async () => {
    const p = performanceOf('realtime_run')
    renderWithProviders(<ReadTrend performance={p} />)
    // The chart is decorative to assistive technology: the table carries the numbers.
    const svg = document.querySelector('svg.nm-rep-trend-chart') as SVGElement
    expect(svg.getAttribute('aria-hidden')).toBe('true')
    const control = screen.getByRole('button', { name: 'The reads of each batch, as a table' })
    expect(control).toHaveAttribute('aria-expanded', 'false')
    const table = await openTable()
    expect(control).toHaveAttribute('aria-expanded', 'true')
    expect(table).toHaveAccessibleName(p.batch_reads_window)
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([p.batch_axis_label, p.reads_axis_label])
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual(['1', '2', '3'])
    expect(rows.map((r) => within(r).getByRole('cell').textContent)).toEqual(['120', '340', '290'])
    // The axis labels and the window are visible text, as sent.
    const figure = screen.getByRole('figure')
    expect(within(figure).getByText(p.batch_reads_window)).toBeInTheDocument()
    expect(within(figure).getAllByText(p.reads_axis_label).length).toBeGreaterThan(0)
    expect(within(figure).getAllByText(p.batch_axis_label).length).toBeGreaterThan(0)
    expect(await axeViolations(document.body)).toEqual([])
  })

  it('numbers the batches from the session, states why earlier ones are missing and leaves gaps, never zeros', async () => {
    const p = performanceOf('realtime_window')
    renderWithProviders(<ReadTrend performance={p} />)
    expect(screen.getByText(p.batch_reads_note)).toBeInTheDocument()
    expect(screen.getAllByText(p.batch_reads_window).length).toBeGreaterThan(0)
    // Two missing values split the line: two segments, no point drawn at zero.
    const lines = document.querySelectorAll('svg.nm-rep-trend-chart polyline')
    expect(lines).toHaveLength(2)
    const pointsOf = (el: Element) => (el.getAttribute('points') ?? '').trim().split(/\s+/)
    expect(pointsOf(lines[0])).toHaveLength(10)
    expect(pointsOf(lines[1])).toHaveLength(p.batch_reads.length - 12)
    const table = await openTable()
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(p.batch_reads.length)
    expect(within(rows[0]).getByRole('rowheader').textContent).toBe(String(p.first_batch))
    expect(within(rows[99]).getByRole('rowheader').textContent).toBe('250')
    expect(within(rows[10]).getByRole('cell').textContent).toBe('--')
    expect(within(rows[11]).getByRole('cell').textContent).toBe('--')
    expect(within(rows[12]).getByRole('cell').textContent).toBe('112')
  })

  it('a lone value between gaps is drawn as a point', () => {
    const p = { ...performanceOf('realtime_run'), batch_reads: [null, 50, null, 10, 20] }
    renderWithProviders(<ReadTrend performance={p} />)
    const svg = document.querySelector('svg.nm-rep-trend-chart') as SVGElement
    expect(svg.querySelectorAll('polyline')).toHaveLength(1)
    const points = svg.querySelectorAll('[data-lone-point]')
    expect(points).toHaveLength(1)
    // A zero-length round-capped stroke of fixed width: it does not stretch with the chart.
    expect(points[0].getAttribute('vector-effect')).toBe('non-scaling-stroke')
  })

  it('nothing in the stretched chart is text or a circle: the tick labels are page text', () => {
    const p = performanceOf('realtime_window')
    const { container } = renderWithProviders(<ReadTrend performance={p} />)
    const svg = container.querySelector('svg.nm-rep-trend-chart') as SVGElement
    expect(svg.getAttribute('preserveAspectRatio')).toBe('none')
    expect(svg.querySelectorAll('text, circle')).toHaveLength(0)
    for (const el of svg.querySelectorAll('polyline, line')) {
      expect(el.getAttribute('vector-effect')).toBe('non-scaling-stroke')
    }
    const ticks = [...container.querySelectorAll('[data-tick]')].map((t) => [t.getAttribute('data-tick'), t.textContent])
    expect(ticks).toEqual([['y-max', '199'], ['y-min', '0'], ['x-first', '151'], ['x-last', '250']])
    // The ticks repeat numbers the table carries: hidden from assistive technology with the chart.
    for (const t of container.querySelectorAll('[data-tick]')) expect(t.closest('[aria-hidden="true"]')).not.toBeNull()
  })

  it('draws nothing without batch reads', () => {
    const p = { ...performanceOf('realtime_run'), batch_reads: [], batch_reads_window: '', first_batch: 0 }
    const { container } = renderWithProviders(<ReadTrend performance={p} />)
    expect(container.querySelector('svg.nm-rep-trend-chart')).toBeNull()
    expect(screen.queryByRole('button')).toBeNull()
  })
})
