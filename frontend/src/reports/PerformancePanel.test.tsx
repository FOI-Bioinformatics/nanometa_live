import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { PerformancePanel } from './PerformancePanel'

const performanceOf = (name: string) => {
  const p = fixture('reports', name).view?.performance
  if (!p) throw new Error(`reports.${name} has no performance`)
  return p
}

const card = () => screen.getByRole('region', { name: /^Live Performance/ })

describe('PerformancePanel', () => {
  it('shows the five figures as sent and marks the estimates with the estimate note', () => {
    const p = performanceOf('realtime_run')
    renderWithProviders(<PerformancePanel performance={p} />)
    const tiles = [...card().querySelectorAll('.nm-rep-kpi')]
    expect(tiles.map((t) => t.querySelector('.nm-rep-kpi-label')?.textContent)).toEqual(p.kpis.map((k) => k.label))
    expect(tiles.map((t) => t.querySelector('.nm-rep-kpi-value')?.textContent)).toEqual(p.kpis.map((k) => k.text))
    p.kpis.forEach((k, i) => {
      expect(tiles[i].getAttribute('title')).toBe(k.estimated ? p.estimate_note : null)
      expect(tiles[i].hasAttribute('data-estimated')).toBe(k.estimated)
    })
    // The note is also visible text beside the figures, not only a tooltip.
    expect(within(card()).getByText(p.estimate_note)).toBeVisible()
  })

  it('lists the alerts with a badge for each level, never red', () => {
    const p = performanceOf('realtime_run')
    renderWithProviders(<PerformancePanel performance={p} />)
    const list = within(card()).getByRole('list', { name: 'Alerts' })
    const items = within(list).getAllByRole('listitem')
    expect(items.map((i) => i.textContent)).toEqual(p.alerts.map((a) => `${a.level_label}${a.message}`))
    for (const item of items) {
      const badge = item.querySelector('[data-level]') as HTMLElement
      expect(['caution', 'info', 'neutral']).toContain(badge.getAttribute('data-tone'))
      expect(badge.querySelector('svg')).not.toBeNull()
    }
    expect(items[1].querySelector('[data-level]')?.getAttribute('data-level')).toBe('error')
  })

  it('states the alerts not listed and the entries that could not be read', () => {
    const p = performanceOf('realtime_window')
    renderWithProviders(<PerformancePanel performance={p} />)
    expect(within(card()).getAllByRole('listitem')).toHaveLength(25)
    expect(within(card()).getByText(p.alerts_hidden_note)).toBeInTheDocument()
  })

  it('without alerts shows no alert list', () => {
    const p = { ...performanceOf('realtime_run'), alerts: [] }
    renderWithProviders(<PerformancePanel performance={p} />)
    expect(within(card()).queryByRole('list', { name: 'Alerts' })).toBeNull()
  })
})
