import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { OrganismTable } from './OrganismTable'

const all = fixture('organisms', 'all_samples').view

type Row = (typeof all.rows)[number]
const row = (taxid: number, reads: number, abundance: number, rank = 'S'): Row => ({
  taxid, name: `Taxon ${taxid}`, rank, reads, abundance, abundance_text: `${abundance}%`, read_support: 'high', watched: false, validation: [], can_validate: false,
})
const bodyRows = () => within(screen.getAllByRole('rowgroup')[1]).getAllByRole('row')
const firstColumn = () => bodyRows().map((r) => within(r).getAllByRole('cell')[0].textContent)

describe('OrganismTable', () => {
  it('lists the selected rows with name, rank word, reads and abundance text', () => {
    const rows = all.rows.slice(0, 5)
    renderWithProviders(<OrganismTable rows={rows} view={all} />)
    expect(screen.getByText('This table shows all technical details from the analysis. Most operators can use the visual cards above for easier interpretation.')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Organism Name', 'Classification Level', 'DNA Sequences', 'Abundance (%)',
    ])
    const cells = bodyRows().map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))
    expect(cells).toEqual(rows.map((r) => [
      r.name, all.rank_labels[r.rank], r.reads.toLocaleString('en-US'), r.abundance_text,
    ]))
  })

  it('sorts by reads and by abundance as numbers', async () => {
    // As text "100" < "1000" < "9"; as numbers 9 < 100 < 1000.
    const rows = [row(1, 100, 10.25), row(2, 1000, 100), row(3, 9, 9.5)]
    renderWithProviders(<OrganismTable rows={rows} view={all} />)
    expect(firstColumn()).toEqual(['Taxon 1', 'Taxon 2', 'Taxon 3'])       // the selected rows' order
    const reads = screen.getByRole('button', { name: /DNA Sequences/ })
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['Taxon 3', 'Taxon 1', 'Taxon 2'])
    expect(screen.getByRole('columnheader', { name: /DNA Sequences/ })).toHaveAttribute('aria-sort', 'ascending')
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['Taxon 2', 'Taxon 1', 'Taxon 3'])
    expect(screen.getByRole('columnheader', { name: /DNA Sequences/ })).toHaveAttribute('aria-sort', 'descending')
    await userEvent.click(screen.getByRole('button', { name: /Abundance/ }))
    expect(firstColumn()).toEqual(['Taxon 3', 'Taxon 1', 'Taxon 2'])
    await userEvent.click(screen.getByRole('button', { name: /Abundance/ }))
    expect(firstColumn()).toEqual(['Taxon 2', 'Taxon 1', 'Taxon 3'])
    // A third click returns to the selected rows' order.
    await userEvent.click(screen.getByRole('button', { name: /Abundance/ }))
    expect(firstColumn()).toEqual(['Taxon 1', 'Taxon 2', 'Taxon 3'])
  })

  it('pages by 25', async () => {
    const rows = Array.from({ length: 60 }, (_, i) => row(i + 1, 1000 - i, 50 - i / 2))
    renderWithProviders(<OrganismTable rows={rows} view={all} />)
    expect(bodyRows()).toHaveLength(25)
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(bodyRows()).toHaveLength(25)
    expect(firstColumn()[0]).toBe('Taxon 26')
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(bodyRows()).toHaveLength(10)
    expect(screen.getByText('Page 3 of 3')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })

  it('returns to the first page when the rows change', async () => {
    const rows = Array.from({ length: 60 }, (_, i) => row(i + 1, 1000 - i, 50 - i / 2))
    const { rerender } = renderWithProviders(<OrganismTable rows={rows} view={all} />)
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    rerender(<OrganismTable rows={rows.slice(0, 30)} view={all} />)
    expect(screen.getByText('Page 1 of 2')).toBeInTheDocument()
  })

  it('shows no page control for one page', () => {
    renderWithProviders(<OrganismTable rows={all.rows.slice(0, 3)} view={all} />)
    expect(screen.queryByRole('button', { name: 'Next page' })).toBeNull()
  })
})
