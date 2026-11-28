import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { ExportMenu } from './ExportMenu'

const all = fixture('organisms', 'all_samples')
const values = { ranks: ['S', 'S1'], min: 0.5, top: 25 }
const items = [
  ['Export Report (TXT)', 'txt'],
  ['Export Data (CSV)', 'csv'],
  ['Export Excel (XLSX)', 'xlsx'],
] as const

async function open() {
  await userEvent.click(screen.getByRole('button', { name: 'Export' }))
}

describe('ExportMenu', () => {
  it('each format links to the export route with the current sample and filters', async () => {
    renderWithProviders(
      <ExportMenu view={all.view} filters={all.filters} values={values} sample={null} selectedCount={12} />,
    )
    expect(screen.getByRole('button', { name: 'Export' })).toHaveAttribute('aria-expanded', 'false')
    await open()
    for (const [name, format] of items) {
      const link = screen.getByRole('link', { name })
      expect(link).toHaveAttribute('href',
        `/api/v1/organisms/export?format=${format}&ranks=S&ranks=S1&min_abundance=0.5&top=25`)
      expect(link).toHaveAttribute('download')
    }
  })

  it('names the sample in the route, and sends only what differs from the defaults', async () => {
    const defaults = { ranks: all.filters.default_ranks, min: all.filters.default_min_abundance, top: all.filters.default_top }
    renderWithProviders(
      <ExportMenu view={all.view} filters={all.filters} values={defaults} sample="barcode 02/x" selectedCount={5} />,
    )
    await open()
    expect(screen.getByRole('link', { name: 'Export Data (CSV)' })).toHaveAttribute('href',
      '/api/v1/samples/barcode%2002%2Fx/organisms/export?format=csv')
  })

  it("is disabled, with the view's message as its title, in a state without rows", async () => {
    const view = fixture('organisms', 'no_output').view
    renderWithProviders(
      <ExportMenu view={view} filters={all.filters} values={values} sample={null} selectedCount={0} />,
    )
    await open()
    expect(screen.queryAllByRole('link')).toEqual([])
    for (const [name] of items) {
      const item = screen.getByRole('button', { name })
      expect(item).toHaveAttribute('aria-disabled', 'true')
      expect(item).toHaveAttribute('title', view.message)
      expect(item).toHaveAccessibleDescription(view.message)
    }
    // The disabled items take focus, so the reason can be reached by keyboard.
    screen.getByRole('button', { name: 'Export Data (CSV)' }).focus()
    expect(screen.getByRole('button', { name: 'Export Data (CSV)' })).toHaveFocus()
  })

  it('is disabled, with the sentence the server would answer as its title, when the filters select nothing', async () => {
    renderWithProviders(
      <ExportMenu view={all.view} filters={all.filters} values={values} sample={null} selectedCount={0} />,
    )
    await open()
    expect(screen.queryAllByRole('link')).toEqual([])
    const item = screen.getByRole('button', { name: 'Export Data (CSV)' })
    expect(item).toHaveAttribute('title', all.filters.no_rows_to_export)
    expect(item).toHaveAccessibleDescription(all.filters.no_rows_to_export)
  })

  it('is disabled, with the Not current sentence as its title, while the view is not current', async () => {
    renderWithProviders(
      <ExportMenu view={all.view} filters={all.filters} values={values} sample={null} selectedCount={4}
        stale={{ receivedAt: new Date(2026, 10, 28, 9, 30, 5).getTime() }} />,
    )
    await open()
    expect(screen.queryAllByRole('link')).toEqual([])
    expect(screen.getByRole('button', { name: 'Export Data (CSV)' })).toHaveAttribute('title', 'Not current, received 09:30:05')
  })

  it('closes on Escape', async () => {
    renderWithProviders(
      <ExportMenu view={all.view} filters={all.filters} values={values} sample={null} selectedCount={3} />,
    )
    await open()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('link', { name: 'Export Data (CSV)' })).toBeNull()
  })
})
