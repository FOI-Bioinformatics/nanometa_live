import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { OrganismCard } from './OrganismCard'

const mixed = fixture('organisms', 'watched_detected_and_not').view
const [tularensis, anthracis, ecoli] = mixed.watched
const undetected = mixed.watched.find((w) => !w.detected)!

function renderCard(row: Parameters<typeof OrganismCard>[0]['row'], view = mixed) {
  return renderWithProviders(<ul><OrganismCard row={row} view={view} /></ul>)
}
const card = () => screen.getByRole('listitem')

describe('OrganismCard', () => {
  it('a detected watched row shows its status, threat label with its meaning, reads and support word', () => {
    renderCard(tularensis)
    expect(within(card()).getByRole('heading', { name: tularensis.name })).toBeInTheDocument()
    expect(within(card()).getByText(tularensis.status_label)).toBeInTheDocument()
    expect(within(card()).getByText(tularensis.threat_label)).toHaveAttribute('title', tularensis.threat_meaning)
    expect(within(card()).getByText('900', { selector: '.nm-count' })).toBeInTheDocument()
    expect(card()).toHaveTextContent('DNA sequences identified')
    expect(card()).toHaveTextContent(`${tularensis.abundance_text} of all DNA sequences`)
    const support = within(card()).getByText(mixed.read_support_labels.high)
    expect(support.closest('[title]')).toHaveAttribute('title', mixed.read_support_tooltip)
    expect(card()).toHaveTextContent('Identified at Species level')
    const fill = card().querySelector('[data-bar-fill]') as HTMLElement
    expect(fill.style.width).toBe('34.63%')
  })

  it('shows the annotation when the row has one', () => {
    renderCard({ ...tularensis, annotation: 'Select agent, see protocol' })
    expect(screen.getByText('Select agent, see protocol')).toBeInTheDocument()
  })

  it('an undetected watched row says Not detected and shows no bar value', () => {
    renderCard(undetected)
    expect(within(card()).getByText(undetected.status_label)).toBeInTheDocument()
    expect(within(card()).getByText('Not detected')).toBeInTheDocument()
    expect(within(card()).getByText('Not detected in this sample')).toBeInTheDocument()
    expect(card()).not.toHaveTextContent('of all DNA sequences')
    expect(card()).not.toHaveTextContent('Identified at')
    expect(card().querySelector('.nm-count')).toBeNull()
    expect((card().querySelector('[data-bar-fill]') as HTMLElement).style.width).toBe('0%')
    expect(within(card()).getByText(mixed.read_support_labels.none)).toBeInTheDocument()
  })

  it('validation badges show method, label and detail for each level', () => {
    const expected = { validated: 'info', partial: 'caution', failed: 'caution', no_data: 'neutral' } as const
    const seen = new Set<string>()
    for (const row of [tularensis, anthracis, ecoli]) {
      const { unmount } = renderCard(row)
      for (const b of row.validation) {
        const badge = card().querySelector(`[data-validation="${b.level}"][data-method="${b.method}"]`) as HTMLElement
        expect(badge).not.toBeNull()
        expect(badge).toHaveTextContent(b.method)
        expect(badge).toHaveTextContent(b.label)
        // The detail is printed beside the badge, once, and is not the hidden copy.
        const detail = within(card()).getByText(b.detail)
        expect(detail.closest('.mantine-VisuallyHidden-root')).toBeNull()
        expect(detail).toBeVisible()
        expect(badge.parentElement).toContainElement(detail)
        // The word and an icon, and a tone that is neither green nor red.
        expect(badge.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
        expect(badge).toHaveAttribute('data-tone', expected[b.level])
        for (const el of [badge, ...Array.from(badge.querySelectorAll('*'))]) {
          expect(el.getAttribute('data-tone') ?? '').not.toMatch(/^(ok|danger)$/)
          expect(el.getAttribute('style') ?? '').not.toMatch(/--nm-tone-(ok|danger)/)
        }
        seen.add(b.level)
      }
      unmount()
    }
    expect([...seen].sort()).toEqual(['failed', 'no_data', 'partial', 'validated'])
  })

  it('a report row shows its validation result, and nothing without one', () => {
    const checked = mixed.rows.find((r) => r.validation.length > 0)!
    expect(checked.watched).toBe(false)
    const { unmount } = renderCard(checked)
    const [b] = checked.validation
    const badge = card().querySelector(`[data-validation="${b.level}"][data-method="${b.method}"]`) as HTMLElement
    expect(badge).toHaveTextContent(b.label)
    expect(b.detail).toMatch(/Checked on demand 2026-09-21 14:20\.$/)
    expect(within(card()).getByText(b.detail)).toBeVisible()
    unmount()
    renderCard(mixed.rows.find((r) => r.rank === 'S' && r.validation.length === 0)!)
    expect(card().querySelector('[data-validation]')).toBeNull()
  })

  it('shows read support by its word and icon in a neutral or caution tone', () => {
    for (const [row, tone] of [[tularensis, 'neutral'], [ecoli, 'neutral'], [undetected, 'neutral']] as const) {
      const { unmount } = renderCard(row)
      const badge = card().querySelector('[data-read-support]') as HTMLElement
      expect(badge).toHaveTextContent(mixed.read_support_labels[row.read_support])
      expect(badge.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
      expect(badge.getAttribute('data-tone')).toBe(tone)
      unmount()
    }
    renderCard({ ...ecoli, read_support: 'low' })
    expect(card().querySelector('[data-read-support]')).toHaveAttribute('data-tone', 'caution')
  })

  it('a detected watched card carries the watched (red) edge and an undetected one does not', () => {
    const { unmount } = renderCard(tularensis)
    expect(card()).toHaveAttribute('data-tone', 'danger')
    expect(card()).not.toHaveAttribute('data-undetected')
    unmount()
    renderCard(undetected)
    expect(card()).toHaveAttribute('data-tone', 'neutral')
    expect(card()).toHaveAttribute('data-undetected')
  })

  it('shows a filled star for a detected watched row and an empty one for an undetected row', () => {
    const { unmount } = renderCard(tularensis)
    expect(card().querySelector('[data-star="filled"]')).not.toBeNull()
    expect(card().querySelector('[data-star="empty"]')).toBeNull()
    unmount()
    renderCard(undetected)
    expect(card().querySelector('[data-star="empty"]')).not.toBeNull()
    expect(card().querySelector('[data-star="filled"]')).toBeNull()
    // Outside the shell (the catalogue) the star is a mark: nothing to press.
    expect(within(card()).queryByRole('button')).toBeNull()
  })

  it('a subspecies row reads Subspecies', () => {
    const view = fixture('organisms', 'subspecies').view
    const row = view.rows.find((r) => r.rank === 'S1')!
    renderCard(row, view)
    expect(card()).toHaveTextContent('Identified at Subspecies level')
    expect(card()).not.toHaveTextContent('S1')
    expect(card()).toHaveTextContent(row.name)
    expect(card()).toHaveTextContent(`${row.abundance_text} of all DNA sequences`)
  })

  it('has no accessibility violations for a detected and an undetected card', async () => {
    const a = renderCard(anthracis)
    expect(await axeViolations(a.container)).toEqual([])
    a.unmount()
    const b = renderCard(undetected)
    expect(await axeViolations(b.container)).toEqual([])
  })
})
