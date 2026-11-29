import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { ReportsLoaded } from './ReportsPage'

const live = fixture('reports', 'realtime_run').view!

/** The page of a run with 96 samples and the 25 taxa the API sends at most. */
function ninetySix() {
  const samples = Array.from({ length: 96 }, (_, i) => `barcode${String(i + 1).padStart(2, '0')}`)
  const taxa = Array.from({ length: 25 }, (_, t) => ({
    taxid: 1000 + t,
    name: `Taxon ${t}`,
    total: 96 * (25 - t),
    counts: samples.map(() => 25 - t),
  }))
  return { ...live, taxpasta: { samples, taxa, summary: 'top 25 taxa across 96 sample(s)' } }
}

describe('TaxpastaPanel', () => {
  it('a 96-sample abundance table keeps the page within 3,500 elements, the Taxon column in view', () => {
    const { container } = renderWithProviders(<ReportsLoaded view={ninetySix()} frameKey="k" />)
    const region = screen.getByRole('region', { name: /^Standardized abundance/ })
    const table = within(region).getByRole('table')
    expect(within(table).getAllByRole('columnheader')).toHaveLength(98)
    expect(within(table).getAllByRole('row')).toHaveLength(26)
    // The taxon names stay in view when the table scrolls sideways.
    for (const name of within(table).getAllByRole('rowheader')) expect(name).toHaveClass('nm-rep-sticky')
    // The scrolling box is reachable from the keyboard.
    expect(table.closest('.nm-rep-scroll')).toHaveAttribute('tabindex', '0')
    expect(container.querySelectorAll('*').length).toBeLessThanOrEqual(3500)
  })
})
