import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { SampleSelect } from './SampleSelect'

const input = () => screen.getByRole('combobox', { name: 'Sample' })

async function openList() {
  await userEvent.click(input())
  return screen.getAllByRole('option')
}

describe('SampleSelect', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('lists All Samples first, then every sample by display_name', async () => {
    const body = fixture('samples', 'two')
    await renderWithData(<SampleSelect />, { seed: { samples: body } })
    expect(input()).toHaveValue('All Samples')
    const options = await openList()
    expect(options.map((o) => o.textContent)).toEqual(['All Samples', ...body.samples.map((s) => s.display_name)])
  })

  it('marks a sample without output, a negative control and one with unreadable reports, and hides none', async () => {
    const body = fixture('samples', 'ninety_six')
    await renderWithData(<SampleSelect />, { seed: { samples: body } })
    const options = await openList()
    expect(options).toHaveLength(body.samples.length + 1)
    expect(screen.getByRole('option', { name: 'barcode07, no data' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'barcode96, negative control' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'barcode13, 2 unreadable reports' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'barcode01' })).toBeInTheDocument()
  })

  it('writes the choice to the sample search parameter and clears it for All Samples', async () => {
    const { router } = await renderWithData(<SampleSelect />, { seed: { samples: fixture('samples', 'two') } })
    await openList()
    await userEvent.click(screen.getByRole('option', { name: 'barcode02' }))
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    expect(input()).toHaveValue('barcode02')
    await openList()
    await userEvent.click(screen.getByRole('option', { name: 'All Samples' }))
    expect(router.state.location.search).toEqual({})
    expect(router.state.location.searchStr).toBe('')
    expect(input()).toHaveValue('All Samples')
  })

  it('keeps a selected sample that has left the list, marked "not in this results folder"', async () => {
    await renderWithData(<SampleSelect />, { seed: { samples: fixture('samples', 'two') }, url: '/?sample=barcode99' })
    // The mark is visible without opening the list, beside the input, and describes it.
    expect(input()).toHaveValue('barcode99')
    expect(input()).toHaveAttribute('title', 'barcode99')
    const mark = screen.getByText('not in this results folder')
    expect(mark).toBeVisible()
    expect(input()).toHaveAccessibleDescription('not in this results folder')
    await openList()
    expect(screen.getByRole('option', { name: 'barcode99, not in this results folder' })).toBeInTheDocument()
  })

  it('shows the marks of the selected sample beside the input', async () => {
    await renderWithData(<SampleSelect />, { seed: { samples: fixture('samples', 'ninety_six') }, url: '/?sample=barcode13' })
    expect(input()).toHaveValue('barcode13')
    expect(input()).toHaveAccessibleDescription('2 unreadable reports')
  })

  it('says so when the results folder has no samples yet', async () => {
    await renderWithData(<SampleSelect />, { seed: { samples: { epoch: 1, samples: [] } } })
    expect(screen.getByText('No samples in this results folder yet')).toBeInTheDocument()
  })
})
