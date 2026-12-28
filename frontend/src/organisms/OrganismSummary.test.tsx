import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { OrganismSummary } from './OrganismSummary'

const all = fixture('organisms', 'all_samples').view

describe('OrganismSummary', () => {
  it("shows organisms found, sequences analysed, the identified share as the API's text, and the most abundant selected row", () => {
    const top = all.rows[0]
    renderWithProviders(<OrganismSummary view={all} mostAbundant={top} />)
    expect(screen.getByRole('heading', { name: 'Organism Analysis Summary' })).toBeInTheDocument()
    expect(screen.getByText('125', { selector: '.nm-count' })).toBeInTheDocument()
    expect(screen.getByText('Organisms Found')).toBeInTheDocument()
    expect(screen.getByText('2,599', { selector: '.nm-count' })).toBeInTheDocument()
    expect(screen.getByText('DNA Sequences Analyzed')).toBeInTheDocument()
    expect(screen.getByText(all.classification_rate_text)).toBeInTheDocument()
    const identified = screen.getByText('Sequences Identified')
    expect(identified).toHaveAttribute('title', expect.stringContaining('Values below 50% may indicate database limitations'))
    expect(screen.getByText('Most Abundant:')).toBeInTheDocument()
    expect(screen.getByText(top.name)).toBeInTheDocument()
    expect(screen.getByText(`(${top.abundance_text})`)).toBeInTheDocument()
  })

  it('says N/A for the most abundant organism when no row is selected', () => {
    renderWithProviders(<OrganismSummary view={all} mostAbundant={null} />)
    expect(screen.getByText('N/A')).toBeInTheDocument()
  })

  it("renders each state's title and message verbatim", () => {
    for (const name of ['no_results', 'no_output', 'not_measured', 'error']) {
      const view = fixture('organisms', name).view
      const { unmount } = renderWithProviders(<OrganismSummary view={view} mostAbundant={null} />)
      expect(screen.getByText(view.title)).toBeInTheDocument()
      expect(screen.getByText(view.message)).toBeInTheDocument()
      // A state with no data is never shown as counts of zero.
      expect(screen.queryByText('Organisms Found')).toBeNull()
      expect(document.querySelector('.nm-count')).toBeNull()
      unmount()
    }
  })

  it('shows every note', () => {
    const view = fixture('organisms', 'negative_control_and_unreadable').view
    expect(view.notes.length).toBe(2)
    renderWithProviders(<OrganismSummary view={view} mostAbundant={view.rows[0]} />)
    for (const note of view.notes) expect(screen.getByText(note)).toBeInTheDocument()
  })

  it('shows the notes of a state with no rows too, and still no figures', () => {
    for (const name of ['no_output', 'not_measured']) {
      const view = { ...fixture('organisms', name).view, notes: ['1 report could not be read - its reads are not in these counts', 'This sample is declared a negative control.'] }
      const { unmount } = renderWithProviders(<OrganismSummary view={view} mostAbundant={null} />)
      for (const note of view.notes) expect(screen.getByText(note)).toBeInTheDocument()
      expect(screen.getByText(view.title)).toBeInTheDocument()
      expect(document.querySelector('.nm-count')).toBeNull()
      unmount()
    }
  })

  it('has no accessibility violations in its ok and an error state', async () => {
    const ok = renderWithProviders(<OrganismSummary view={all} mostAbundant={all.rows[0]} />)
    expect(await axeViolations(ok.container)).toEqual([])
    ok.unmount()
    const err = renderWithProviders(<OrganismSummary view={fixture('organisms', 'error').view} mostAbundant={null} />)
    expect(await axeViolations(err.container)).toEqual([])
  })
})
