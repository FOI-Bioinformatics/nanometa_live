import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { SampleSelect } from './SampleSelect'

const input = () => screen.getByRole('combobox', { name: 'Sample' })
// The input's description: the selected sample's marks, beside the input.
const description = () => document.getElementById(input().getAttribute('aria-describedby') as string) as HTMLElement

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

  it('counts the alerts a sample raises on its own, before its other marks', async () => {
    await renderWithData(<SampleSelect />, { seed: { samples: fixture('samples', 'ninety_six') } })
    await openList()
    const critical = screen.getByRole('option', { name: 'barcode36, 1 alert' })
    expect(within(critical).getByText('1 alert').closest('[data-tone]')).toHaveAttribute('data-tone', 'danger')
    const moderate = screen.getByRole('option', { name: 'barcode12, 2 alerts' })
    expect(within(moderate).getByText('2 alerts').closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
  })

  it('keeps the end of a long selected name in the input and the whole name in the list', async () => {
    const body = structuredClone(fixture('samples', 'two'))
    const long = [1, 2].map((n) => `2026_field_exercise_LVS_dilution_replicate${n}`)
    body.samples.forEach((s, i) => { s.name = long[i]; s.display_name = long[i] })
    await renderWithData(<SampleSelect />, { seed: { samples: body }, url: `/?sample=${long[1]}` })
    expect((input() as HTMLInputElement).value).toMatch(/^2026_.*….*replicate2$/)
    expect(input()).toHaveAttribute('title', long[1])
    const options = await openList()
    expect(options.map((o) => o.textContent)).toEqual(['All Samples', ...long])
    // Typing searches the whole name, also the middle of the one shown cut.
    await userEvent.clear(input())
    await userEvent.type(input(), 'LVS_dilution_replicate2')
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual([long[1]])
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
    const mark = within(description()).getByText('not in this results folder')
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
    await renderWithData(<SampleSelect />, { seed: { samples: { epoch: 1, samples: [], server_time: 0 } } })
    expect(screen.getByText('No samples in this results folder yet')).toBeInTheDocument()
  })

  it('draws every mark on the data of a sample in the caution colour, with its words, in the list and beside the input', async () => {
    await renderWithData(<SampleSelect />, { seed: { samples: fixture('samples', 'ninety_six') }, url: '/?sample=barcode13' })
    const caution = toneStyle('caution').bg
    const beside = description().querySelectorAll<HTMLElement>('[data-sample-mark]')
    expect([...beside].map((m) => m.textContent)).toEqual(['2 unreadable reports'])
    await openList()
    const marks = [...document.querySelectorAll<HTMLElement>('[role="option"] [data-sample-mark]')]
      .filter((m) => !/alerts?$/.test(m.textContent))
    expect(marks.map((m) => m.textContent).sort()).toEqual(['2 unreadable reports', 'negative control', 'no data'])
    for (const m of [...beside, ...marks]) {
      expect(m.getAttribute('data-tone')).toBe('caution')
      expect(m.getAttribute('style')).toContain(caution)
    }
  })
})
