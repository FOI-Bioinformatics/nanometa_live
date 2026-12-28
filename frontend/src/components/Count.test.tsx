import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { renderWithProviders } from '../test/render'
import { Count } from './Count'

describe('Count', () => {
  it('formats 34096 as 34,096 with tabular numerals', () => {
    renderWithProviders(<Count value={34096} />)
    const el = screen.getByText('34,096')
    expect(el.className).toContain('nm-count')
  })

  it('formats zero and small values without separators', () => {
    renderWithProviders(<Count value={0} />)
    expect(screen.getByText('0')).toBeTruthy()
  })
})
