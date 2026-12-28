import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { TechnicalStats } from './TechnicalStats'
import { WORDS } from './words'

describe('TechnicalStats', () => {
  it('the technical statistics render only when opened, ten lines verbatim', async () => {
    const lines = fixture('qc', 'fastp').view.technical
    expect(lines).toHaveLength(10)
    renderWithProviders(<TechnicalStats lines={lines} />)
    const toggle = screen.getByRole('button', { name: WORDS.technicalTitle })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    // Closed: nothing of the section is in the document.
    for (const line of lines) expect(screen.queryByText(line.text)).toBeNull()
    expect(screen.queryByText(WORDS.technicalLead)).toBeNull()
    expect(document.querySelectorAll('[data-qc-line]')).toHaveLength(0)

    await userEvent.setup().click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const region = screen.getByRole('region', { name: WORDS.technicalTitle })
    expect(within(region).getByText(WORDS.technicalLead)).toBeInTheDocument()
    const shown = [...region.querySelectorAll('[data-qc-line]')]
    expect(shown.map((el) => el.getAttribute('data-qc-line'))).toEqual(lines.map((l) => l.key))
    expect(shown.map((el) => el.textContent)).toEqual(lines.map((l) => l.text))
    // Under the four headings of the current interface, in its order.
    expect(within(region).getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual([
      WORDS.groupFiltering, WORDS.groupRemoval, WORDS.groupClassification, WORDS.groupFiles])
    expect(within(region).getByText(WORDS.removalNote)).toBeInTheDocument()

    await userEvent.setup().click(toggle)
    expect(document.querySelectorAll('[data-qc-line]')).toHaveLength(0)
  })

  it('a line that states an error or nothing is shown as sent', async () => {
    const lines = fixture('qc', 'error').view.technical
    renderWithProviders(<TechnicalStats lines={lines} />)
    await userEvent.setup().click(screen.getByRole('button', { name: WORDS.technicalTitle }))
    expect(screen.getByText(lines[0].text)).toBeInTheDocument()
    expect(screen.getByText(lines[6].text)).toHaveTextContent('Classified reads: --')
  })
})
