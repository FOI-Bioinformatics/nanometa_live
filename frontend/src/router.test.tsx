import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { validateRootSearch } from './router'
import { useSelectedSample } from './shell/useSelectedSample'
import { renderWithData } from './test/render'
import { installStreamFakes, uninstallStreamFakes } from './test/streamFakes'

function Probe() {
  const [sample, setSample] = useSelectedSample()
  return (
    <>
      <output>{sample === null ? 'all' : sample}</output>
      <button type="button" onClick={() => setSample('007')}>pick</button>
      <button type="button" onClick={() => setSample(null)}>clear</button>
    </>
  )
}

describe('router', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('accepts a sample name as text and drops anything else', () => {
    expect(validateRootSearch({ sample: 'barcode01' })).toEqual({ sample: 'barcode01' })
    expect(validateRootSearch({ sample: '' })).toEqual({})
    expect(validateRootSearch({ sample: ['a', 'b'] })).toEqual({})
    expect(validateRootSearch({})).toEqual({})
  })

  it('keeps a digit-only sample name as text, in both directions', async () => {
    const { router } = await renderWithData(<Probe />, { url: '/?sample=007' })
    expect(screen.getByRole('status')).toHaveTextContent('007')
    await userEvent.click(screen.getByRole('button', { name: 'clear' }))
    expect(screen.getByRole('status')).toHaveTextContent('all')
    expect(router.state.location.searchStr).toBe('')
    await userEvent.click(screen.getByRole('button', { name: 'pick' }))
    expect(screen.getByRole('status')).toHaveTextContent('007')
    expect(router.state.location.searchStr).toBe('?sample=007')
  })

  it('keeps the selected sample when the route changes', async () => {
    const { router } = await renderWithData(<Probe />, { url: '/?sample=barcode02' })
    await act(async () => {
      await router.navigate({ to: '/catalogue', search: (prev: Record<string, unknown>) => prev })
    })
    expect(router.state.location.pathname).toBe('/catalogue')
    expect(screen.getByRole('status')).toHaveTextContent('barcode02')
  })
})
