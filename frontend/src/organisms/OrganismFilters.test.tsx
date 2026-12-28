import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OrganismFilters } from './OrganismFilters'

const filters = fixture('organisms', 'all_samples').filters
const labels = filters.ranks_offered.map((o) => o.label)

async function renderFilters(url = '/organisms') {
  const result = await renderWithData(<OrganismFilters filters={filters} />, { url })
  // Everything after the first render is asserted to need no request.
  const fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  return { ...result, fetchMock }
}

describe('OrganismFilters', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.unstubAllGlobals()
  })

  it('offers the ranks the API offers, with its labels', async () => {
    await renderFilters()
    const boxes = screen.getAllByRole('checkbox')
    expect(boxes.map((b) => (b as HTMLInputElement).labels?.[0].textContent?.trim())).toEqual(labels)
    // The defaults are on: species and genus.
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual(
      filters.ranks_offered.map((o) => filters.default_ranks.includes(o.code)),
    )
    expect(screen.getByLabelText('Show Top:')).toHaveValue(filters.default_top)
    expect(screen.getByLabelText('Minimum Abundance (%):')).toHaveValue(filters.default_min_abundance)
    expect(screen.getByText('Display top N organisms by abundance')).toBeInTheDocument()
    expect(screen.getByText('Hide organisms below this abundance (%); 0 shows all')).toBeInTheDocument()
  })

  it('a change writes the URL and redraws without a request', async () => {
    const { router, fetchMock } = await renderFilters()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Subspecies' }))
    expect(router.state.location.search).toMatchObject({ ranks: ['S', 'S1', 'G'] })
    expect(screen.getByRole('checkbox', { name: 'Subspecies' })).toBeChecked()
    const min = screen.getByLabelText('Minimum Abundance (%):')
    await userEvent.clear(min)
    await userEvent.type(min, '2.5')
    expect(router.state.location.search).toMatchObject({ min: '2.5' })
    const top = screen.getByLabelText('Show Top:')
    await userEvent.clear(top)
    await userEvent.type(top, '40')
    expect(router.state.location.search).toMatchObject({ top: '40' })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('shows a value outside the limits as normalised once the field loses focus', async () => {
    const { router } = await renderFilters()
    const min = screen.getByLabelText('Minimum Abundance (%):')
    await userEvent.clear(min)
    await userEvent.type(min, '500')
    expect(router.state.location.search).toMatchObject({ min: '100' })
    expect(min).toHaveValue(500)
    await userEvent.tab()
    expect(min).toHaveValue(100)
    const top = screen.getByLabelText('Show Top:')
    await userEvent.clear(top)
    await userEvent.type(top, '1')
    await userEvent.tab()
    expect(top).toHaveValue(filters.top_min)
  })

  it("keeps a typed 0 as 0 and accepts a value below 0.1", async () => {
    const { router } = await renderFilters()
    const min = screen.getByLabelText('Minimum Abundance (%):')
    await userEvent.clear(min)
    await userEvent.type(min, '0')
    expect(router.state.location.search).toMatchObject({ min: '0' })
    await userEvent.clear(min)
    await userEvent.type(min, '0.05')
    expect(router.state.location.search).toMatchObject({ min: '0.05' })
    await userEvent.tab()
    expect(min).toHaveValue(0.05)
  })

  it("Reset returns to the API's defaults and clears the parameters", async () => {
    const { router } = await renderFilters('/organisms?ranks=F&min=5&top=50&sample=barcode01')
    expect(screen.getByRole('checkbox', { name: 'Family' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Species' })).not.toBeChecked()
    expect(screen.getByLabelText('Minimum Abundance (%):')).toHaveValue(5)
    expect(screen.getByLabelText('Show Top:')).toHaveValue(50)
    await userEvent.click(screen.getByRole('button', { name: 'Reset' }))
    const search = router.state.location.search as Record<string, unknown>
    expect(search.ranks).toBeUndefined()
    expect(search.min).toBeUndefined()
    expect(search.top).toBeUndefined()
    expect(search.sample).toBe('barcode01')
    expect(screen.getByRole('checkbox', { name: 'Species' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Family' })).not.toBeChecked()
    expect(screen.getByLabelText('Minimum Abundance (%):')).toHaveValue(filters.default_min_abundance)
    expect(screen.getByLabelText('Show Top:')).toHaveValue(filters.default_top)
    await act(async () => {})
  })
})
