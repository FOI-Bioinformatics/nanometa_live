import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { AlertCard } from './AlertCard'

const mixed = fixture('alerts', 'mixed_tiers').panel.cards
const card = () => screen.getByRole('listitem', { name: /./ })

async function renderCard(c: (typeof mixed)[number]) {
  return renderWithData(<ul><AlertCard card={c} /></ul>)
}

describe('AlertCard', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('shows name, common name, reads with separators, abundance, and the recommendation on critical and high', async () => {
    const [critical, high, watched] = mixed
    for (const [c, reads] of [[critical, '5,400'], [high, '800']] as const) {
      const { unmount } = await renderCard(c)
      expect(card()).toHaveTextContent(c.name)
      expect(card()).toHaveTextContent(c.common_name)
      const metrics = card().querySelector('.nm-card-metrics') as HTMLElement
      expect(within(metrics).getByText(reads, { selector: '.nm-count' })).toBeInTheDocument()
      expect(card()).toHaveTextContent(`${reads} DNA matches`)
      expect(card()).toHaveTextContent(`${c.abundance_pct.toFixed(2)}% of sample`)
      expect(card()).toHaveTextContent(`Recommended Action: ${c.recommendation as string}`)
      unmount()
    }
    await renderCard(watched)
    expect(card()).toHaveTextContent('Escherichia coli')
    expect(card()).toHaveTextContent('310 matches')
    expect(card()).not.toHaveTextContent('Recommended Action')
  })

  it('names the tier with its word and icon', async () => {
    const words = ['CRITICAL - PATHOGEN DETECTED', 'HIGH RISK', 'MODERATE']
    for (const [i, c] of mixed.entries()) {
      const { unmount } = await renderCard(c)
      const tier = card().querySelector('[data-tier]') as HTMLElement
      expect(tier.getAttribute('data-tier')).toBe(c.tier)
      expect(tier.textContent).toBe(words[i])
      expect(tier.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
      unmount()
    }
  })

  it('shows read support where it is sent (critical and high), and none on a watched card', async () => {
    const [critical, high, watched] = mixed
    expect(high.confidence).not.toBeNull()
    expect(watched.confidence).toBeNull()
    for (const c of [critical, high]) {
      const { unmount } = await renderCard(c)
      expect(card()).toHaveTextContent('High read support')
      unmount()
    }
    await renderCard(watched)
    expect(card()).not.toHaveTextContent('read support')
  })

  it('shows "or <name>" for ambiguous_with', async () => {
    await renderCard(mixed[1])
    expect(within(card()).getByRole('heading', { level: 4 }).textContent).toBe('Burkholderia mallei or Burkholderia pseudomallei')
  })

  it('shows a name it was sent as it was sent', async () => {
    await renderCard({ ...mixed[0], name: 'Unknown organism', common_name: '' })
    expect(within(card()).getByRole('heading', { level: 4 }).textContent).toBe('Unknown organism')
  })

  it('shows the validation badge text for validated and for validation_pending, and none without validation', async () => {
    for (const name of ['validated', 'validation_pending']) {
      const c = fixture('alerts', name).panel.cards[0]
      const validation = c.validation as NonNullable<typeof c.validation>
      const { unmount } = await renderCard(c)
      const badge = card().querySelector('[data-validation]') as HTMLElement
      expect(badge.textContent).toBe(validation.label)
      expect(badge.getAttribute('title')).toBe(validation.detail)
      expect(badge.getAttribute('data-validation')).toBe(validation.status)
      expect(badge.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
      unmount()
    }
    expect(fixture('alerts', 'validated').panel.cards[0].validation?.label).toBe('Validated · 96% identity (in 1 of 2 samples)')
    await renderCard(mixed[0])
    expect(card().querySelector('[data-validation]')).toBeNull()
  })
})
