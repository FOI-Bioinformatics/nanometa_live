import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { ValidationResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { MatchQualityChart } from './MatchQualityChart'
import { WORDS } from './words'

type View = ValidationResponse['view']
type Row = View['rows'][number]

const populated = fixture('validation', 'populated').view
const row = (fields: Partial<Row>): Row => ({ ...populated.rows[0], ...fields })
const bars = (el: HTMLElement) => [...el.querySelectorAll('[data-bar]')]
const table = () => screen.getByRole('table', { name: new RegExp(`^${WORDS.chartTitle}`) })

/** The style attribute of `el` and of every element inside it. */
function styles(el: Element): string {
  return [el, ...el.querySelectorAll('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('MatchQualityChart', () => {
  it('the chart draws one bar per BLAST result with a positive identity, its range and the reference line, labelled by species and sample', () => {
    const view: View = {
      ...populated,
      rows: [
        row({ key: 'a', species: 'Bacillus anthracis', sample_id: 'barcode01', identity_mean: 97.5, identity_min: 92, identity_max: 99, identity_below_reference: false }),
        row({ key: 'b', species: 'Bacillus anthracis', sample_id: 'barcode02', identity_mean: 95, identity_min: null, identity_max: null, identity_below_reference: false }),
        row({ key: 'c', species: 'Escherichia coli', sample_id: 'barcode01', identity_mean: null, identity_min: null, identity_max: null, identity_below_reference: null }),
      ],
      reference_identity: 90,
      reference_label: '90% minimum for confidence',
      identity_below_reference_text: null,
    }
    const { container } = renderWithProviders(<MatchQualityChart view={view} />)
    // One bar per measured identity, in the order of the results; no bar
    // for the result whose identity was not measured, and no gap either.
    expect(bars(container).map((b) => b.getAttribute('data-bar'))).toEqual(['a', 'b'])
    expect(container.querySelector('[data-gap]')).toBeNull()
    // A range only where both ends were measured, never a bar from 0.
    expect([...container.querySelectorAll('[data-range]')].map((r) => r.getAttribute('data-range'))).toEqual(['a'])
    // The line at the view's identity, with the API's label.
    expect(container.querySelector('[data-reference]')).not.toBeNull()
    expect(container.textContent).toContain('90% minimum for confidence')
    // Two samples' results of one species are told apart.
    const rows = within(table()).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual([
      'Bacillus anthracis (barcode01)', 'Bacillus anthracis (barcode02)'])
    expect(rows[0]).toHaveTextContent('92-99')
    expect(rows[1]).toHaveTextContent('--')
    expect(table().querySelector('caption')).toHaveTextContent('90% minimum for confidence: 90')
    expect(screen.getAllByText(WORDS.chartY).length).toBeGreaterThan(0)
    // Neutral bars: Python said none is below the line.
    expect(bars(container).map((b) => b.getAttribute('data-tone'))).toEqual(['neutral', 'neutral'])
    expect(container.querySelector('[data-below-reference]')).toBeNull()
  })

  it('a result below the reference line is a caution bar', () => {
    const below = '1 result has a mean identity below the 90% minimum for confidence.'
    const view: View = {
      ...populated,
      rows: [
        // The tone follows Python's field, not a comparison in the browser:
        // the second bar's number is above the line, the field says below.
        row({ key: 'a', identity_mean: 85, identity_below_reference: false }),
        row({ key: 'b', identity_mean: 95, identity_below_reference: true }),
      ],
      identity_below_reference_text: below,
    }
    const { container } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(bars(container).map((b) => b.getAttribute('data-tone'))).toEqual(['neutral', 'caution'])
    // Colour is not the only signal: the sentence states it.
    expect(screen.getByText(below)).toBeInTheDocument()
    expect(styles(container)).not.toMatch(/tone-(ok|danger)/)
  })

  it("the chart says why it is empty, in the API's words", () => {
    const text = 'Every BLAST check failed; see the result cards below.'
    const view: View = {
      ...populated,
      rows: populated.rows.map((r) => ({ ...r, identity_mean: null, identity_min: null, identity_max: null, identity_below_reference: null })),
      identity_chart_empty_text: text,
    }
    const { container } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(screen.getByText(text)).toBeInTheDocument()
    expect(container.querySelector('svg')).toBeNull()
    expect(screen.queryByRole('table')).toBeNull()
  })
})
