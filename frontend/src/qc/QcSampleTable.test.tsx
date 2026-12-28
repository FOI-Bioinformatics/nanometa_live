import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { QcSampleBreakdown, QcSampleTable } from './QcSampleTable'
import { WORDS } from './words'

const every = fixture('qc_samples', 'every_status')
type Row = (typeof every.table.rows)[number]
const base = every.table.rows[0]
const banded = (value: number | null) => (value === null
  ? { value: null, text: '--', level: 'not_measured' as const, label: 'Not measured' }
  : { value, text: `${value.toFixed(1)}%`, level: 'good' as const, label: 'Good' })
const row = (sample: string, position: number, reads: number | null, rate: number | null): Row => ({
  ...base, sample, display_name: sample, position, reads_cumul: reads, rate_cumul: banded(rate),
})
const bodyRows = () => within(screen.getAllByRole('rowgroup')[1]).getAllByRole('row')
const firstColumn = () => bodyRows().map((r) => (r.querySelector('.nm-qc-st-name') as HTMLElement).textContent)
const headerRows = () => within(screen.getAllByRole('rowgroup')[0]).getAllByRole('row')

describe('QcSampleTable', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('the table groups Cumulative and Latest batch under their headings', async () => {
    await renderWithData(<QcSampleTable rows={every.table.rows} />)
    expect(screen.getByRole('heading', { name: WORDS.breakdownTitle })).toBeInTheDocument()
    expect(screen.getByText(WORDS.breakdownSubtitle)).toBeInTheDocument()
    const [groups, columns] = headerRows()
    const top = within(groups).getAllByRole('columnheader')
    expect(top.map((h) => h.textContent)).toEqual([
      'Sample', 'Cumulative (since run start)', 'Latest batch', 'Avg. Q score', 'Status'])
    expect(top[1]).toHaveAttribute('colspan', '2')
    expect(top[1]).toHaveAttribute('scope', 'colgroup')
    expect(top[2]).toHaveAttribute('colspan', '2')
    expect(within(columns).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Filtered reads', 'Classification rate', 'Filtered reads', 'Classification rate'])
    // Each column header carries the current interface's tooltip.
    expect(top[3]).toHaveAttribute('title', WORDS.tipMeanQ)
    expect(top[4]).toHaveAttribute('title', WORDS.tipStatus)
    expect(within(columns).getAllByRole('columnheader').map((h) => h.getAttribute('title'))).toEqual([
      WORDS.tipCumulReads, WORDS.tipCumulRate, WORDS.tipLatestReads, WORDS.tipLatestRate])
    const r = every.table.rows[1]
    const cells = within(bodyRows()[1]).getAllByRole('cell').map((c) => c.textContent)
    expect(cells).toEqual([r.display_name, '1,000', '60.0%Fair', '1,000', '60.0%Fair', '15Good', 'Review'])
    expect(screen.getByText(WORDS.breakdownFootnote)).toBeInTheDocument()
  })

  it('shows each status and band by its word and icon, never green or red', async () => {
    await renderWithData(<QcSampleTable rows={every.table.rows} />)
    const marked = document.querySelectorAll('[data-qc-status], [data-level]')
    expect(marked).toHaveLength(every.table.rows.length * 4)
    for (const el of marked) {
      expect(['neutral', 'caution']).toContain(el.getAttribute('data-tone'))
      expect(el.querySelector('svg')).not.toBeNull()
    }
  })

  it('sorts by filtered reads and by rate as numbers, not measured last', async () => {
    // As text "100" < "1,000" < "9"; as numbers 9 < 100 < 1000; not measured last.
    const rows = [row('s1', 0, 100, 9.5), row('s2', 1, 1000, null), row('s3', 2, null, 80), row('s4', 3, 9, 10)]
    await renderWithData(<QcSampleTable rows={rows} />)
    const reads = screen.getAllByRole('button', { name: /Filtered reads/ })[0]
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['s4', 's1', 's2', 's3'])
    expect(reads.closest('th')).toHaveAttribute('aria-sort', 'ascending')
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['s2', 's1', 's4', 's3'])
    // As text "10.0%" < "80.0%" < "9.5%"; as numbers 9.5 < 10 < 80; not measured last.
    const rate = screen.getAllByRole('button', { name: /Classification rate/ })[0]
    await userEvent.click(rate)
    expect(firstColumn()).toEqual(['s1', 's4', 's3', 's2'])
    await userEvent.click(rate)
    expect(firstColumn()).toEqual(['s3', 's4', 's1', 's2'])
    await userEvent.click(rate)
    expect(firstColumn()).toEqual(['s1', 's2', 's3', 's4'])           // the order sent
  })

  it("sorting by Sample restores the server's order", async () => {
    // The server's order (position) is not the order of the names as text.
    const rows = [row('barcode10', 0, 5, 50), row('barcode2', 1, 7, 50), row('barcode1', 2, 6, 50)]
    await renderWithData(<QcSampleTable rows={rows} />)
    await userEvent.click(screen.getAllByRole('button', { name: /Filtered reads/ })[0])
    expect(firstColumn()).toEqual(['barcode10', 'barcode1', 'barcode2'])
    const sample = screen.getByRole('button', { name: /^Sample/ })
    await userEvent.click(sample)
    expect(firstColumn()).toEqual(['barcode10', 'barcode2', 'barcode1'])
    expect(sample.closest('th')).toHaveAttribute('aria-sort', 'ascending')
    await userEvent.click(sample)
    expect(firstColumn()).toEqual(['barcode1', 'barcode2', 'barcode10'])
  })

  it('sorts statuses by the rank the API sends', async () => {
    // As words: Complete, Issue, No Data, Review. By rank: Issue first.
    await renderWithData(<QcSampleTable rows={every.table.rows} />)
    const status = screen.getByRole('button', { name: /^Status/ })
    await userEvent.click(status)
    expect(firstColumn()).toEqual(['barcode03', 'barcode02', 'barcode01', 'barcode04'])
    await userEvent.click(status)
    expect(firstColumn()).toEqual(['barcode01', 'barcode02', 'barcode03', 'barcode04'])
  })

  it('sorts statuses by the number sent, never by the status code', async () => {
    // A rank sent as a number is sorted as one, whatever the code beside it;
    // only a rank sent as null (No Data) sorts last.
    const ranked = { ...every.table.rows[3], status_rank: 3 }
    const rows = [every.table.rows[0], every.table.rows[2], ranked]
    await renderWithData(<QcSampleTable rows={rows} />)
    const status = screen.getByRole('button', { name: /^Status/ })
    await userEvent.click(status)
    await userEvent.click(status)
    expect(firstColumn()).toEqual(['barcode04', 'barcode01', 'barcode03'])
  })

  it('No Data sorts last in either direction, as a value not measured', async () => {
    const rows = [...every.table.rows].reverse()   // barcode04 (No Data) sent first
    await renderWithData(<QcSampleTable rows={rows} />)
    const status = screen.getByRole('button', { name: /^Status/ })
    await userEvent.click(status)
    expect(firstColumn().at(-1)).toBe('barcode04')
    await userEvent.click(status)
    expect(firstColumn().at(-1)).toBe('barcode04')
    expect(firstColumn()).toEqual(['barcode01', 'barcode02', 'barcode03', 'barcode04'])
  })

  it('pages at 25 with 10, 25, 50 and 100 offered', async () => {
    const many = fixture('qc_samples', 'ninety_six').table.rows
    expect(many).toHaveLength(96)
    await renderWithData(<QcSampleTable rows={many} />)
    expect(bodyRows()).toHaveLength(25)
    expect(screen.getByText('Page 1 of 4')).toBeInTheDocument()
    const size = screen.getByRole('combobox', { name: 'Rows per page' })
    expect([...(size as HTMLSelectElement).options].map((o) => o.value)).toEqual(['10', '25', '50', '100'])
    await userEvent.selectOptions(size, '100')
    expect(bodyRows()).toHaveLength(96)
    await userEvent.selectOptions(size, '10')
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(firstColumn()[0]).toBe(many[10].display_name)
  })

  it('a not-measured rate shows the mark, never 0%', async () => {
    await renderWithData(<QcSampleTable rows={every.table.rows} />)
    const control = bodyRows()[3]
    const cells = within(control).getAllByRole('cell')
    expect(cells[2]).toHaveTextContent('--Not measured')
    expect(cells[3]).toHaveTextContent(/^--$/)
    expect(cells[4]).toHaveTextContent('--Not measured')
    expect(control.textContent).not.toMatch(/\b0%|0\.0%/)
    expect(cells[2].querySelector('[data-level]')).toHaveAttribute('data-tone', 'caution')
  })

  it('marks negative controls', async () => {
    await renderWithData(<QcSampleTable rows={every.table.rows} />)
    const control = bodyRows().find((r) => r.textContent?.includes('barcode04')) as HTMLElement
    expect(within(control).getByText('negative control')).toBeInTheDocument()
    expect(bodyRows()[0].querySelector('[data-sample-mark]')).toBeNull()
  })

  it('states an empty table, no results and an error in words', async () => {
    for (const name of ['empty', 'no_results', 'error']) {
      const body = fixture('qc_samples', name)
      const { unmount } = await renderWithData(<QcSampleBreakdown />, {
        answers: { '/qc/samples': () => Response.json(body) },
      })
      const text = await screen.findByText(body.table.message)
      expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(WORDS.perSampleHeading + WORDS.perSampleQualifier)
      expect(text.closest('[data-view-state]')).toHaveAttribute('data-view-state', body.table.state)
      expect(screen.queryByRole('table')).toBeNull()
      unmount()
    }
  })
})
