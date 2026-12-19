import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import type { ValidationResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { BlastTable } from './BlastTable'
import { WORDS } from './words'

type Row = ValidationResponse['view']['rows'][number]

const populated = fixture('validation', 'populated').view
const row = (fields: Partial<Row>): Row => ({ ...populated.rows[0], ...fields })
const bodyRows = () => within(screen.getAllByRole('rowgroup')[1]).getAllByRole('row')
const keys = () => bodyRows().map((r) => r.getAttribute('data-key'))
const header = (name: string) => screen.getByRole('button', { name })

describe('BlastTable', () => {
  it("the table has Dash's columns and sorts as numbers, not measured last", async () => {
    const rows = [
      row({ key: 'a', species: 'Alpha', status: 'partial', status_rank: 1, badge: 'Partial', percent_validated: 60, total_reads: 900 }),
      row({ key: 'b', species: 'Bravo', status: 'confirmed', status_rank: 0, badge: 'Confirmed', percent_validated: 85, total_reads: null }),
      row({ key: 'c', species: 'Charlie', status: 'confirmed', status_rank: 0, badge: 'Confirmed', percent_validated: 95, total_reads: 1000 }),
      row({ key: 'd', species: 'Delta', status: 'low', status_rank: 2, badge: 'Low Confidence', percent_validated: null, total_reads: 80 }),
    ]
    renderWithProviders(<BlastTable rows={rows} />)
    const headers = within(screen.getAllByRole('rowgroup')[0]).getAllByRole('columnheader')
    expect(headers.map((h) => h.textContent)).toEqual([
      WORDS.colSpecies, WORDS.colSample, WORDS.colTotal, WORDS.colConfirmed, WORDS.colConfirmedPct, WORDS.colMatch,
      WORDS.colRange, WORDS.colAlign, WORDS.colReadAlignment, WORDS.colReference, WORDS.colGenome, WORDS.colStatus])
    // Nine headers carry Dash's tooltip; Species, Sample and Status have none.
    expect(headers.map((h) => h.getAttribute('title'))).toEqual([
      null, null, WORDS.tipTotal, WORDS.tipConfirmed, WORDS.tipConfirmedPct, WORDS.tipMatch, WORDS.tipRange,
      WORDS.tipAlign, WORDS.tipReadAlignment, WORDS.tipReference, WORDS.tipGenome, null])
    // Dash's order: status rank, then Confirmed % descending.
    expect(keys()).toEqual(['c', 'b', 'a', 'd'])
    // The Status cell is the badge word, not the status code.
    expect(within(bodyRows()[3]).getByText('Low Confidence')).toBeInTheDocument()
    expect(within(bodyRows()[3]).queryByText('low')).toBeNull()
    // A count not measured is "--", never 0.
    expect(within(bodyRows()[1]).getAllByRole('cell')[2]).toHaveTextContent('--')
    // By number: 80 < 900 < 1000, the one not measured last either way.
    await userEvent.click(header(WORDS.colTotal))
    expect(keys()).toEqual(['d', 'a', 'c', 'b'])
    await userEvent.click(header(WORDS.colTotal))
    expect(keys()).toEqual(['c', 'a', 'd', 'b'])
    expect(screen.getAllByRole('columnheader')[2]).toHaveAttribute('aria-sort', 'descending')
    // The third click returns to Dash's order.
    await userEvent.click(header(WORDS.colTotal))
    expect(keys()).toEqual(['c', 'b', 'a', 'd'])
    await userEvent.click(header(WORDS.colConfirmedPct))
    expect(keys()).toEqual(['a', 'b', 'c', 'd'])
  })

  it('a status cell is told by its word and tone: low and failed amber, confirmed neutral, never green or red (VAL-101)', () => {
    const rows = [
      row({ key: 'c', status: 'confirmed', status_rank: 0, badge: 'Confirmed' }),
      row({ key: 'l', status: 'low', status_rank: 2, badge: 'Low Confidence' }),
      row({ key: 'f', status: 'failed', status_rank: 4, badge: 'Failed' }),
    ]
    renderWithProviders(<BlastTable rows={rows} />)
    const cell = (key: string) => screen.getAllByRole('row').find((r) => r.getAttribute('data-key') === key)!
      .querySelector('[data-status]') as HTMLElement
    expect(['c', 'l', 'f'].map((k) => cell(k).getAttribute('data-tone'))).toEqual(['neutral', 'caution', 'caution'])
    for (const k of ['l', 'f']) expect(cell(k).getAttribute('style')).toMatch(/tone-caution/)
    for (const k of ['c', 'l', 'f']) expect(cell(k).getAttribute('style') ?? '').not.toMatch(/tone-(ok|danger)/)
    expect(cell('f')).toHaveTextContent('Failed')
  })

  it('pages at 25 with 10, 25, 50 and 100 offered', async () => {
    const rows = Array.from({ length: 60 }, (_, i) => row({ key: `k${i}`, species: `S${i}`, percent_validated: 100 - i }))
    renderWithProviders(<BlastTable rows={rows} />)
    expect(bodyRows()).toHaveLength(25)
    const size = screen.getByRole('combobox', { name: 'Rows per page' })
    expect(within(size).getAllByRole('option').map((o) => o.textContent)).toEqual(['10', '25', '50', '100'])
    expect(size).toHaveValue('25')
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(keys()[0]).toBe('k25')
    await userEvent.selectOptions(size, '100')
    expect(bodyRows()).toHaveLength(60)
  })
})
