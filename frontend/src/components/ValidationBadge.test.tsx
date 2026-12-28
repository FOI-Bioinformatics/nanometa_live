import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { renderWithProviders } from '../test/render'
import { ValidationBadge } from './ValidationBadge'

describe('ValidationBadge', () => {
  it('prints the detail beside the badge as visible text when asked', () => {
    const { container } = renderWithProviders(
      <ValidationBadge status="partial" method="BLAST" label="Partial Match" detail="64% verified (14 of 22 reads)" detailVisible />)
    const badge = container.querySelector('[data-validation="partial"]') as HTMLElement
    expect(badge).toHaveTextContent('BLAST: Partial Match')
    expect(badge).toHaveAttribute('data-tone', 'caution')
    expect(badge.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
    const detail = screen.getByText('64% verified (14 of 22 reads)')
    expect(detail.closest('.mantine-VisuallyHidden-root')).toBeNull()
    expect(detail).toBeVisible()
  })

  it('keeps the detail as the title and a hidden description when it is not printed', () => {
    const { container } = renderWithProviders(
      <ValidationBadge status="validated" label="Validated" detail="96% identity" />)
    const badge = container.querySelector('[data-validation]') as HTMLElement
    expect(badge.textContent).toBe('Validated')
    expect(badge).toHaveAttribute('title', '96% identity')
    expect(screen.getByText('96% identity').closest('.mantine-VisuallyHidden-root')).not.toBeNull()
  })

  it('has no accessibility violations in either form', async () => {
    const a = renderWithProviders(<ValidationBadge status="failed" method="minimap2" label="10%" detail="10% (18/180) MapQ:17" detailVisible />)
    expect(await axeViolations(a.container)).toEqual([])
    a.unmount()
    const b = renderWithProviders(<ValidationBadge status="no_data" label="N/A" detail="not available" />)
    expect(await axeViolations(b.container)).toEqual([])
  })
})
