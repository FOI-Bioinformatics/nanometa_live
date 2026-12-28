import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { components } from '../api/schema'
import { fixture, index } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { QualityCard } from './QualityCard'

type Quality = components['schemas']['QualityCardView']
const LEVELS: Quality['level'][] = ['excellent', 'good', 'fair', 'poor', 'pending', 'no_reads', 'error']

describe('QualityCard', () => {
  it('the quality card shows its word and icon, never green or red', () => {
    const seen = new Set<string>()
    for (const name of index.dashboard) {
      const quality = fixture('dashboard', name).view.quality
      seen.add(quality.level)
      const { unmount } = renderWithProviders(<QualityCard quality={quality} />)
      const card = document.querySelector('[data-quality-level]') as HTMLElement
      expect(card.getAttribute('data-quality-level')).toBe(quality.level)
      expect(screen.getByText(quality.label)).toBeInTheDocument()
      if (quality.mean_q_text) expect(screen.getByText(quality.mean_q_text)).toBeInTheDocument()
      expect(screen.getByText('Sample Quality')).toBeInTheDocument()
      expect(card.querySelector('svg')).not.toBeNull()
      unmount()
    }
    expect(seen.size).toBeGreaterThanOrEqual(4)
    // Every level the API can send, including those no fixture holds.
    for (const level of LEVELS) {
      const { unmount } = renderWithProviders(
        <QualityCard quality={{ level, label: 'Word', mean_q: null, mean_q_text: '' }} />)
      const card = document.querySelector('[data-quality-level]') as HTMLElement
      expect(['neutral', 'caution', 'info'], level).toContain(card.getAttribute('data-tone'))
      expect(card.innerHTML, level).not.toMatch(/--nm-tone-(ok|danger)-/)
      unmount()
    }
  })
})
