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
        row({ key: 'a', species: 'Bacillus anthracis', sample_id: 'barcode01', identity_mean: 97.5, identity_min: 92, identity_max: 99, identity_text: '97.5%', identity_range_text: '92.0-99.0', identity_below_reference: false }),
        row({ key: 'b', species: 'Bacillus anthracis', sample_id: 'barcode02', identity_mean: 95, identity_min: null, identity_max: null, identity_text: '95.0%', identity_range_text: '', identity_below_reference: false }),
        row({ key: 'c', species: 'Escherichia coli', sample_id: 'barcode01', identity_mean: null, identity_min: null, identity_max: null, identity_below_reference: null }),
      ],
      reference_identity: 90,
      reference_label: '90% minimum for confidence',
      identity_below_reference_text: null,
      chart_keys: ['a', 'b'],
      chart_remainder_text: null,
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
    expect(rows[0]).toHaveTextContent('92.0-99.0')
    expect(rows[1]).toHaveTextContent('--')
    expect(table().querySelector('caption')).toHaveTextContent('90% minimum for confidence: 90')
    expect(screen.getAllByText(WORDS.chartY).length).toBeGreaterThan(0)
    // Neutral bars: Python said none is below the line.
    expect(bars(container).map((b) => b.getAttribute('data-tone'))).toEqual(['neutral', 'neutral'])
    expect(container.querySelector('[data-below-reference]')).toBeNull()
  })

  it('a result below the reference line is a caution bar', () => {
    // A sentinel no browser could derive from the rows: the sentence is the API's.
    const below = 'SENTINEL: the API states which results are below the line.'
    const view: View = {
      ...populated,
      rows: [
        // The tone follows Python's field, not a comparison in the browser:
        // the first bar's number is below the line, the field says not; the
        // second's is above, the field says below.
        row({ key: 'a', identity_mean: 85, identity_below_reference: false }),
        row({ key: 'b', identity_mean: 95, identity_below_reference: true }),
      ],
      identity_below_reference_text: below,
      chart_keys: ['a', 'b'],
    }
    const { container, unmount } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(bars(container).map((b) => b.getAttribute('data-tone'))).toEqual(['neutral', 'caution'])
    // Colour is not the only signal: the API's sentence states it, verbatim.
    expect(container.querySelector('[data-below-reference]')).toHaveTextContent(new RegExp(`^${below}$`))
    expect(styles(container)).not.toMatch(/tone-(ok|danger)/)
    unmount()
    // A row flagged below with no sentence from the API: none is written.
    const silent = renderWithProviders(<MatchQualityChart view={{ ...view, identity_below_reference_text: null }} />)
    expect(bars(silent.container).map((b) => b.getAttribute('data-tone'))).toEqual(['neutral', 'caution'])
    expect(silent.container.querySelector('[data-below-reference]')).toBeNull()
    expect(silent.container.textContent).not.toMatch(/below the/)
  })

  it('the chart draws exactly the results Python chose, in its order, and states the rest verbatim', () => {
    // Ruling T9-b: past 100 measured results Python chooses the bars (the
    // lowest mean identities) and their order; the browser chooses nothing.
    const rest = 'SENTINEL: the API states how many results the chart leaves to the table.'
    const view: View = {
      ...populated,
      rows: [
        row({ key: 'a', identity_mean: 97 }),
        row({ key: 'b', identity_mean: 85 }),
        row({ key: 'c', identity_mean: 91 }),
        row({ key: 'd', identity_mean: null, identity_min: null, identity_max: null, identity_below_reference: null }),
      ],
      chart_keys: ['c', 'a', 'gone'],
      chart_remainder_text: rest,
    }
    const { container, unmount } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(bars(container).map((b) => b.getAttribute('data-bar'))).toEqual(['c', 'a'])
    expect(container.querySelector('[data-chart-remainder]')).toHaveTextContent(new RegExp(`^${rest}$`))
    unmount()
    const all = renderWithProviders(<MatchQualityChart view={{ ...view, chart_remainder_text: null }} />)
    expect(all.container.querySelector('[data-chart-remainder]')).toBeNull()
  })

  it("the bar titles and the hidden table write identity in the API's texts, never the browser's", () => {
    // Sentinels no browser could format from the numbers.
    const view: View = {
      ...populated,
      rows: [
        row({ key: 'a', species: 'S', sample_id: 'b1', identity_mean: 97.456, identity_min: 92.1, identity_max: 99.9,
          identity_text: 'SENTINEL-MEAN', identity_range_text: 'SENTINEL-RANGE', identity_below_reference: false }),
        row({ key: 'b', species: 'T', sample_id: 'b2', identity_mean: 95, identity_min: null, identity_max: null,
          identity_text: 'SENTINEL-MEAN-2', identity_range_text: '', identity_below_reference: false }),
      ],
      chart_keys: ['a', 'b'],
      chart_remainder_text: null,
    }
    const { container } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(container.querySelector('rect[data-bar="a"] title')?.textContent).toBe('S (b1): SENTINEL-MEAN, range SENTINEL-RANGE')
    expect(container.querySelector('rect[data-bar="b"] title')?.textContent).toBe('T (b2): SENTINEL-MEAN-2')
    const rows = within(table()).getAllByRole('row').slice(1)
    expect([...rows[0].querySelectorAll('td')].map((c) => c.textContent)).toEqual(['SENTINEL-MEAN', 'SENTINEL-RANGE'])
    expect([...rows[1].querySelectorAll('td')].map((c) => c.textContent)).toEqual(['SENTINEL-MEAN-2', '--'])
  })

  it("the chart says why it is empty, in the API's words", () => {
    const text = 'Every BLAST check failed; see the result cards below.'
    const view: View = {
      ...populated,
      rows: populated.rows.map((r) => ({ ...r, identity_mean: null, identity_min: null, identity_max: null, identity_below_reference: null })),
      identity_chart_empty_text: text,
      chart_keys: [],
    }
    const { container } = renderWithProviders(<MatchQualityChart view={view} />)
    expect(screen.getByText(text)).toBeInTheDocument()
    expect(container.querySelector('svg')).toBeNull()
    expect(screen.queryByRole('table')).toBeNull()
  })
})
