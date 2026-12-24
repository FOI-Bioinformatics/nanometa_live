import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardSampleTable, SampleTable } from './SampleTable'

const every = fixture('dashboard_samples', 'every_status')
type Row = (typeof every.rows)[number]
const base = every.rows[0]
const row = (sample: string, reads: number | null, bases: number | null, basesText: string): Row => ({
  ...base, sample, display_name: sample, reads, bases, bases_text: basesText,
})
const bodyRows = () => within(screen.getAllByRole('rowgroup')[1]).getAllByRole('row')
const firstColumn = () => bodyRows().map((r) => (r.querySelector('.nm-st-name') as HTMLElement).textContent)
const noop = () => {}

describe('SampleTable', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('lists every row in the order sent, with the columns of the current interface and the texts sent', async () => {
    await renderWithData(<SampleTable rows={every.rows} selected={null} onSelect={noop} />)
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Sample', 'Watched', 'Status', 'Sample Quality', 'Sequences Analyzed', 'Species', 'Data Size', 'Read Length', 'Match Rate',
    ])
    expect(firstColumn()).toEqual(every.rows.map((r) => r.display_name))
    const cells = within(bodyRows()[1]).getAllByRole('cell').map((c) => c.textContent)
    const r = every.rows[1]
    expect(cells).toEqual([r.display_name, r.alert_text, r.status_label, r.grade_label, '4,000', '1', r.bases_text, r.n50_text, r.match_rate_text])
    // Not measured is "--", never 0; a measured 0 stays 0.
    const error = within(bodyRows()[4]).getAllByRole('cell').map((c) => c.textContent)
    expect(error[4]).toBe('--')
    expect(error[5]).toBe('--')
    const noReads = within(bodyRows()[3]).getAllByRole('cell').map((c) => c.textContent)
    expect(noReads[4]).toBe('0')
    expect(screen.getByText('7 samples')).toBeInTheDocument()
  })

  it("states each sample's watched organisms as sent, coloured by tone, and sorts by their number", async () => {
    await renderWithData(<SampleTable rows={every.rows} selected={null} onSelect={noop} />)
    every.rows.forEach((r, i) => {
      const cell = within(bodyRows()[i]).getAllByRole('cell')[1]
      expect(cell).toHaveTextContent(r.alert_text)
      expect(cell.getAttribute('title')).toBe(r.alert_detail)
      expect(cell.style.color === '').toBe(r.alert_tone === 'neutral')
    })
    const header = screen.getByRole('button', { name: /Watched/ })
    await userEvent.click(header)
    await userEvent.click(header)
    const most = every.rows.reduce((a, b) => ((b.alert_count ?? -1) > (a.alert_count ?? -1) ? b : a))
    expect(firstColumn()[0]).toBe(most.display_name)
  })

  it('shows each status and grade by its word and icon, never green or red', async () => {
    await renderWithData(<SampleTable rows={every.rows} selected={null} onSelect={noop} />)
    for (const el of document.querySelectorAll('[data-status], [data-grade]')) {
      expect(['neutral', 'caution', 'info']).toContain(el.getAttribute('data-tone'))
      expect(el.querySelector('svg')).not.toBeNull()
    }
    expect(document.querySelectorAll('[data-status]')).toHaveLength(every.rows.length)
  })

  it('sorts by sequences as numbers', async () => {
    // As text "100" < "1,000" < "9"; as numbers 9 < 100 < 1000; not measured last.
    const rows = [row('s1', 100, 1, '1 b'), row('s2', 1000, 2, '2 b'), row('s3', null, 3, '3 b'), row('s4', 9, 4, '4 b')]
    await renderWithData(<SampleTable rows={rows} selected={null} onSelect={noop} />)
    const reads = screen.getByRole('button', { name: /Sequences Analyzed/ })
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['s4', 's1', 's2', 's3'])
    expect(screen.getByRole('columnheader', { name: /Sequences Analyzed/ })).toHaveAttribute('aria-sort', 'ascending')
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['s2', 's1', 's4', 's3'])
    await userEvent.click(reads)
    expect(firstColumn()).toEqual(['s1', 's2', 's3', 's4'])           // the order sent
  })

  it('sorts by size as numbers', async () => {
    // As text "1.2 Mb" < "25.0 Mb" < "900.0 kb"; as numbers 900 kb < 1.2 Mb < 25 Mb.
    const rows = [row('a', 1, 25_000_000, '25.0 Mb'), row('b', 1, null, '--'), row('c', 1, 900_000, '900.0 kb'), row('d', 1, 1_200_000, '1.2 Mb')]
    await renderWithData(<SampleTable rows={rows} selected={null} onSelect={noop} />)
    await userEvent.click(screen.getByRole('button', { name: /Data Size/ }))
    expect(firstColumn()).toEqual(['c', 'd', 'a', 'b'])
    await userEvent.click(screen.getByRole('button', { name: /Data Size/ }))
    expect(firstColumn()).toEqual(['a', 'd', 'c', 'b'])
    // The columns of words keep the order sent: only numbers are sorted here.
    expect(screen.queryByRole('button', { name: /^Status/ })).toBeNull()
  })

  it('a row click selects the sample through the URL', async () => {
    const { router } = await renderWithData(<DashboardSampleTable />, {
      answers: { '/dashboard/samples': () => Response.json(every) },
    })
    await screen.findByText('barcode02', { selector: '.nm-st-name' })
    await userEvent.click(within(bodyRows()[1]).getAllByRole('cell')[2])
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    expect(bodyRows()[1]).toHaveAttribute('aria-current', 'true')
    expect(bodyRows()[0]).not.toHaveAttribute('aria-current')
    // The name is a button, so the keyboard reaches the same choice.
    within(bodyRows()[2]).getByRole('button', { name: /barcode03/ }).focus()
    await userEvent.keyboard('{Enter}')
    expect(router.state.location.search).toEqual({ sample: 'barcode03' })
  })

  it('the table marks negative controls and samples without output', async () => {
    await renderWithData(<SampleTable rows={every.rows} selected={null} onSelect={noop} />)
    const control = bodyRows().find((r) => r.textContent?.includes('barcode16')) as HTMLElement
    expect(within(control).getByText('negative control')).toBeInTheDocument()
    const noOutput = bodyRows().find((r) => r.textContent?.includes('barcode07')) as HTMLElement
    expect(within(noOutput).getByText('no data')).toBeInTheDocument()
    const plain = bodyRows()[0]
    expect(plain.querySelector('[data-sample-mark]')).toBeNull()
  })

  it('pages by 25 and offers 10, 25, 50 and 100 rows', async () => {
    const many = fixture('dashboard_samples', 'ninety_six')
    expect(many.rows).toHaveLength(96)
    await renderWithData(<SampleTable rows={many.rows} selected={null} onSelect={noop} />)
    expect(bodyRows()).toHaveLength(25)
    expect(screen.getByText('Page 1 of 4')).toBeInTheDocument()
    const size = screen.getByRole('combobox', { name: 'Rows per page' })
    expect([...(size as HTMLSelectElement).options].map((o) => o.value)).toEqual(['10', '25', '50', '100'])
    await userEvent.selectOptions(size, '100')
    expect(bodyRows()).toHaveLength(96)
    await userEvent.selectOptions(size, '10')
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(firstColumn()[0]).toBe(many.rows[10].display_name)
  })

  it('states an empty table and an error in words', async () => {
    const { unmount } = await renderWithData(<DashboardSampleTable />, {
      answers: { '/dashboard/samples': () => Response.json(fixture('dashboard_samples', 'no_results')) },
    })
    expect(await screen.findByText('No samples in this results folder yet')).toBeInTheDocument()
    unmount()
    const failed = fixture('dashboard_samples', 'error')
    await renderWithData(<DashboardSampleTable />, { answers: { '/dashboard/samples': () => Response.json(failed) } })
    expect(await screen.findByText(failed.error as string)).toBeInTheDocument()
  })
})
