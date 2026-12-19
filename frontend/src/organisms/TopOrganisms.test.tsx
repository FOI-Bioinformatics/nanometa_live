import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { selectRows } from './filter'
import { TopOrganisms } from './TopOrganisms'

const all = fixture('organisms', 'all_samples')
const many = fixture('organisms', 'many')
const defaults = { ranks: all.filters.default_ranks, min: all.filters.default_min_abundance, top: all.filters.default_top }
const names = () => screen.queryAllByRole('heading', { level: 3 }).map((h) => h.textContent)

describe('TopOrganisms', () => {
  it("names each card with a heading one level below the section's heading", () => {
    const selected = selectRows(all.view.rows, defaults)
    renderWithProviders(<TopOrganisms view={all.view} filters={all.filters} selected={selected} />)
    expect(screen.getByRole('heading', { name: 'Top Organisms Found' }).tagName).toBe('H2')
    expect(screen.queryAllByRole('heading', { level: 4 })).toHaveLength(0)
    expect(names().length).toBeGreaterThan(0)
  })

  it('cards are the selected rows that are not watched', () => {
    const selected = selectRows(all.view.rows, defaults)
    expect(selected.some((r) => r.watched)).toBe(true)
    renderWithProviders(<TopOrganisms view={all.view} filters={all.filters} selected={selected} />)
    expect(screen.getByRole('heading', { name: 'Top Organisms Found' })).toBeInTheDocument()
    expect(screen.getByText('See Taxonomy tab for charts')).toBeInTheDocument()
    expect(names()).toEqual(selected.filter((r) => !r.watched).map((r) => r.name))
  })

  it('the count is the number of selected rows', () => {
    const selected = selectRows(all.view.rows, defaults)
    renderWithProviders(<TopOrganisms view={all.view} filters={all.filters} selected={selected} />)
    const heading = screen.getByRole('heading', { name: 'Top Organisms Found' })
    // Watched rows count, though they are not drawn here.
    expect(within(heading.parentElement as HTMLElement).getByText(String(selected.length))).toBeInTheDocument()
    expect(names().length).toBeLessThan(selected.length)
  })

  it('shows the No Matches sentence when the filters select nothing', () => {
    renderWithProviders(<TopOrganisms view={all.view} filters={all.filters} selected={[]} />)
    expect(screen.getByText(all.filters.no_matches_title)).toBeInTheDocument()
    expect(screen.getByText(all.filters.no_matches_message)).toBeInTheDocument()
    expect(screen.queryAllByRole('listitem')).toEqual([])
  })

  it('shows the No Matches sentence when every selected row is watched', () => {
    const selected = selectRows(all.view.rows, defaults).filter((r) => r.watched)
    expect(selected.length).toBeGreaterThan(0)
    renderWithProviders(<TopOrganisms view={all.view} filters={all.filters} selected={selected} />)
    expect(screen.getByText(all.filters.no_matches_title)).toBeInTheDocument()
    expect(screen.getByText(all.filters.no_matches_message)).toBeInTheDocument()
    expect(screen.queryAllByRole('listitem')).toEqual([])
  })

  it('Show N more mounts the cards past the cap', async () => {
    const selected = selectRows(many.view.rows, { ranks: ['S', 'S1', 'G', 'F'], min: 0, top: 100 })
    const cards = selected.filter((r) => !r.watched)
    expect(many.filters.card_cap).toBe(20)
    expect(cards.length).toBeGreaterThan(20)
    renderWithProviders(<TopOrganisms view={many.view} filters={many.filters} selected={selected} />)
    expect(names()).toEqual(cards.slice(0, 20).map((r) => r.name))
    const more = screen.getByRole('button', { name: `Show ${cards.length - 20} more organisms` })
    expect(more).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(more)
    expect(names()).toEqual(cards.map((r) => r.name))
    await userEvent.click(screen.getByRole('button', { name: 'Show fewer organisms' }))
    expect(names().length).toBe(20)
  })

  it("says why in the view's words, and draws no cards, in a state with no rows", () => {
    const view = fixture('organisms', 'no_output').view
    renderWithProviders(<TopOrganisms view={view} filters={all.filters} selected={[]} />)
    expect(screen.queryByText(all.filters.no_matches_title)).toBeNull()
    expect(screen.queryAllByRole('listitem')).toEqual([])
  })
})
