import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { DetectionMeta } from './DetectionMeta'

describe('DetectionMeta', () => {
  it('labels the time as Report generated', () => {
    const r = fixture('pathogen_report', 'alert_one_sample').report
    renderWithProviders(<DetectionMeta report={r} />)
    const term = screen.getByText('Report generated')
    expect(term.tagName).toBe('DT')
    expect(term.nextElementSibling).toHaveTextContent(r.generated_at_text)
    expect(screen.queryByText(/^Reported/)).toBeNull()
  })

  it('lists the rows the report carries, in the order of the current interface', () => {
    const r = fixture('pathogen_report', 'alert_with_negative_control').report
    renderWithProviders(<DetectionMeta report={r} />)
    const terms = screen.getAllByRole('term').map((t) => t.textContent)
    expect(terms).toEqual(['Report generated', 'Name check', 'Detected in', 'Across samples', 'Lineage',
      'Confirmatory validation'])
  })

  it('leaves out each row the report does not carry', () => {
    const r = fixture('pathogen_report', 'not_watched').report
    renderWithProviders(<DetectionMeta report={{ ...r, validation: [] }} />)
    const terms = screen.getAllByRole('term').map((t) => t.textContent)
    expect(terms).toEqual(['Report generated', 'Detected in', 'Across samples'])
  })
})
