import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { DashboardSamples, SampleList } from './SampleList'

const ninetySix = fixture('samples', 'ninety_six')
const list = () => screen.getByRole('listbox', { name: 'Samples' })
const option = (name: string) => within(list()).getByRole('option', { name: new RegExp(`^${name}\\b`) })

describe('SampleList', () => {
  it('renders 96 rows with their marks', () => {
    renderWithProviders(<SampleList samples={ninetySix.samples} selected={null} onSelect={() => {}} />)
    const options = within(list()).getAllByRole('option')
    expect(options).toHaveLength(97)                              // All Samples and 96 samples
    expect(options[0]).toHaveTextContent('All Samples')
    expect(option('barcode07')).toHaveTextContent('no data')
    expect(option('barcode13')).toHaveTextContent('2 unreadable reports')
    expect(option('barcode96')).toHaveTextContent('negative control')
    expect(option('barcode01').textContent).toBe('barcode01')
  })

  it('draws the three marks in the caution colour, with their words', () => {
    renderWithProviders(<SampleList samples={ninetySix.samples} selected={null} onSelect={() => {}} />)
    const marks = [...list().querySelectorAll<HTMLElement>('[data-sample-mark]')]
    expect(marks.map((m) => m.textContent).sort()).toEqual(['2 unreadable reports', 'negative control', 'no data'])
    for (const m of marks) {
      expect(m.getAttribute('data-tone')).toBe('caution')
      expect(m.getAttribute('style')).toContain(toneStyle('caution').bg)
    }
  })

  it('highlights the selected sample in words as well as colour', () => {
    renderWithProviders(<SampleList samples={ninetySix.samples} selected="barcode03" onSelect={() => {}} />)
    expect(option('barcode03')).toHaveAttribute('aria-selected', 'true')
    expect(option('barcode03').querySelector('svg')).not.toBeNull()
    expect(within(list()).getAllByRole('option', { selected: true })).toHaveLength(1)
    expect(option('All Samples')).toHaveAttribute('aria-selected', 'false')
  })

  it('selects by click', async () => {
    const onSelect = vi.fn()
    renderWithProviders(<SampleList samples={ninetySix.samples} selected={null} onSelect={onSelect} />)
    await userEvent.click(option('barcode05'))
    expect(onSelect).toHaveBeenLastCalledWith('barcode05')
    await userEvent.click(option('All Samples'))
    expect(onSelect).toHaveBeenLastCalledWith(null)
  })

  it('takes one tab stop and moves with the arrow keys, Home and End', async () => {
    renderWithProviders(<SampleList samples={ninetySix.samples} selected="barcode02" onSelect={() => {}} />)
    const tabStops = within(list()).getAllByRole('option').filter((o) => o.tabIndex === 0)
    expect(tabStops).toEqual([option('barcode02')])
    await userEvent.tab()
    expect(option('barcode02')).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}')
    expect(option('barcode03')).toHaveFocus()
    await userEvent.keyboard('{ArrowUp}{ArrowUp}{ArrowUp}')
    expect(option('All Samples')).toHaveFocus()
    await userEvent.keyboard('{End}')
    expect(option('barcode96')).toHaveFocus()
    await userEvent.keyboard('{Home}')
    expect(option('All Samples')).toHaveFocus()
  })
})

describe('DashboardSamples', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('selects a row from the keyboard and writes the search parameter', async () => {
    const { router } = await renderWithData(<DashboardSamples />, { seed: { samples: ninetySix } })
    await userEvent.tab()
    expect(option('All Samples')).toHaveFocus()
    await userEvent.keyboard('{ArrowDown}{ArrowDown}{Enter}')
    await act(async () => {})
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    expect(option('barcode02')).toHaveAttribute('aria-selected', 'true')
    await userEvent.keyboard('{ArrowDown} ')
    await act(async () => {})
    expect(router.state.location.search).toEqual({ sample: 'barcode03' })
    await userEvent.keyboard('{Home}{Enter}')
    await act(async () => {})
    expect(router.state.location.search.sample).toBeUndefined()
  })

  it('says that there are no samples yet for an empty list', async () => {
    await renderWithData(<DashboardSamples />, { seed: { samples: { epoch: 1, samples: [], server_time: 0 } } })
    expect(screen.getByText('No samples in this results folder yet')).toBeInTheDocument()
  })
})
