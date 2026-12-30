import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import type { SamplesResponse } from './api/client'
import { middleCut } from './components/middleCut'
import { validateRootSearch } from './router'
import { SampleSelect } from './shell/SampleSelect'
import { useSelectedSample } from './shell/useSelectedSample'
import { renderWithData } from './test/render'
import { installStreamFakes, uninstallStreamFakes } from './test/streamFakes'

function Probe() {
  const [sample, setSample] = useSelectedSample()
  return (
    <>
      <output data-testid="selected">{sample === null ? '<all>' : sample}</output>
      <button type="button" onClick={() => setSample('007')}>pick</button>
      <button type="button" onClick={() => setSample(null)}>clear</button>
    </>
  )
}

const selected = () => screen.getByTestId('selected').textContent

// Names that look like numbers, booleans or null, that need encoding, and a long one.
const NAMES = ['12', '3.5', 'true', 'null', '007', '1e3', '012', '1.0', 'barcode01', 'sample one',
  'a&b=c', '50%', 'run/a', 'x'.repeat(300)]

function samplesNamed(name: string): SamplesResponse {
  return { epoch: 1, samples: [{ name, display_name: name, has_output: true, negative_control: false, unreadable_reports: 0, alert_count: 0, alert_tone: 'neutral' as const }], server_time: 0 }
}

describe('router', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('keeps sample as text, takes the first of a repeated one, and drops an empty one', () => {
    expect(validateRootSearch({ sample: 'barcode01' })).toEqual({ sample: 'barcode01' })
    expect(validateRootSearch({ sample: '' })).toEqual({})
    expect(validateRootSearch({ sample: ['a', 'b'] })).toEqual({ sample: 'a' })
    expect(validateRootSearch({})).toEqual({})
  })

  it.each(NAMES)('round-trips the sample name %s: select, read the URL, reload from it', async (name) => {
    const ui = <><SampleSelect /><Probe /></>
    const first = await renderWithData(ui, { seed: { samples: samplesNamed(name) } })
    await userEvent.click(screen.getByRole('combobox', { name: 'Sample' }))
    await userEvent.click(screen.getByRole('option', { name }))
    expect(selected()).toBe(name)
    const search = first.router.state.location.searchStr
    expect(new URLSearchParams(search).get('sample')).toBe(name)
    first.unmount()

    await renderWithData(ui, { seed: { samples: samplesNamed(name) }, url: `/${search}` })
    expect(selected()).toBe(name)
    // The title holds the whole name; the input shortens a long one.
    expect(screen.getByRole('combobox', { name: 'Sample' })).toHaveAttribute('title', name)
    expect(screen.getByRole('combobox', { name: 'Sample' })).toHaveValue(middleCut(name, 28))
  })

  it('reads ?sample= as All Samples', async () => {
    await renderWithData(<Probe />, { url: '/?sample=' })
    expect(selected()).toBe('<all>')
  })

  it('does not throw on a repeated sample parameter, and takes the first', async () => {
    await renderWithData(<Probe />, { url: '/?sample=barcode01&sample=barcode02' })
    expect(selected()).toBe('barcode01')
  })

  it('writes and clears the parameter', async () => {
    const { router } = await renderWithData(<Probe />, { url: '/?sample=barcode02' })
    await userEvent.click(screen.getByRole('button', { name: 'clear' }))
    expect(selected()).toBe('<all>')
    expect(router.state.location.searchStr).toBe('')
    await userEvent.click(screen.getByRole('button', { name: 'pick' }))
    expect(router.state.location.searchStr).toBe('?sample=007')
  })

  it('keeps the selected sample when the route changes', async () => {
    const { router } = await renderWithData(<Probe />, { url: '/?sample=barcode02' })
    await act(async () => {
      await router.navigate({ to: '/catalogue', search: (prev: Record<string, unknown>) => prev })
    })
    expect(router.state.location.pathname).toBe('/catalogue')
    expect(selected()).toBe('barcode02')
  })
})
