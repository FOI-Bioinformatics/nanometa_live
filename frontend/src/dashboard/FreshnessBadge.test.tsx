import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.age_label.json'
import { ageLabel } from '../components/age'
import { moment } from '../components/format'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { FreshnessBadge } from './FreshnessBadge'

const badge = () => document.querySelector('[data-freshness]') as HTMLElement

describe('FreshnessBadge', () => {
  it('a time of another day carries its date', () => {
    const at = new Date(2026, 11, 20, 16, 40, 2).getTime() / 1000
    renderWithProviders(<FreshnessBadge changedAt={at} serverNow={at + 4 * 86_400} />)
    expect(badge()).toHaveTextContent('Updated: 2026-12-20 16:40:02')
  })

  it('the freshness badge dates the data with the shared age rule', () => {
    const changedAt = fixture('dashboard', 'all_samples').view.data_changed_at as number
    expect(changedAt).toBeGreaterThan(0)
    for (const c of cases.cases) {
      if (c.age_s === null) continue
      const { unmount } = renderWithProviders(<FreshnessBadge changedAt={changedAt} serverNow={changedAt + c.age_s} />)
      expect(badge()).toHaveTextContent(`Updated: ${moment(changedAt * 1000, (changedAt + c.age_s) * 1000)}`)
      expect(badge().querySelector('[data-band]')?.textContent, JSON.stringify(c)).toBe(c.label)
      expect(badge().querySelector('[data-band]')?.getAttribute('data-band')).toBe(c.band)
      // Ageing and old are a caution with an icon; never green or red.
      expect(badge().getAttribute('data-tone')).toBe(c.band === 'ageing' || c.band === 'old' ? 'caution' : 'neutral')
      unmount()
    }
    // Without the server's clock the age is unknown, never a guess from this computer's clock.
    const { unmount } = renderWithProviders(<FreshnessBadge changedAt={changedAt} serverNow={null} />)
    expect(badge().querySelector('[data-band]')?.textContent).toBe(ageLabel(null))
    unmount()
    renderWithProviders(<FreshnessBadge changedAt={null} serverNow={changedAt} />)
    expect(badge()).toHaveTextContent('No data yet')
    expect(screen.queryByText(/Updated:/)).toBeNull()
  })
})
