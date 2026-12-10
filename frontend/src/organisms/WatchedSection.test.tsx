import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { WatchedSection } from './WatchedSection'

const mixed = fixture('organisms', 'watched_detected_and_not')
const many = fixture('organisms', 'many')
const shallow = fixture('organisms', 'shallow_with_caveat')

const render = (body: typeof mixed, stale: { receivedAt: number } | null = null) =>
  renderWithProviders(<WatchedSection view={body.view} filters={body.filters} stale={stale} />)
const names = () => screen.queryAllByRole('heading', { level: 4 }).map((h) => h.textContent)

describe('WatchedSection', () => {
  it("takes the Detected and Not Detected counts and the badge from the API's fields", () => {
    const view = { ...mixed.view, watched_detected: 5, watched_total: 12 }
    renderWithProviders(<WatchedSection view={view} filters={mixed.filters} stale={null} />)
    expect(screen.getByText('5/12')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Detected (5)' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Not Detected (7)' })).toBeInTheDocument()
  })

  it('shows the count as detected/total from the API', () => {
    render(mixed)
    expect(screen.getByRole('heading', { name: 'Watched Organisms' })).toBeInTheDocument()
    expect(screen.getByText('3/9')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Detected (3)' })).toBeInTheDocument()
    expect(names()).toHaveLength(3)
  })

  it('shows 20 detected cards and a Show N more control that mounts the rest', async () => {
    render(many)
    expect(many.filters.card_cap).toBe(20)
    const detected = many.view.watched.filter((w) => w.detected)
    expect(detected.length).toBe(25)
    expect(names()).toEqual(detected.slice(0, 20).map((w) => w.name))
    const more = screen.getByRole('button', { name: 'Show 5 more watched organisms' })
    expect(more).toHaveAttribute('aria-expanded', 'false')
    await userEvent.click(more)
    expect(names()).toEqual(detected.map((w) => w.name))
    const fewer = screen.getByRole('button', { name: 'Show fewer watched organisms' })
    await userEvent.click(fewer)
    expect(names().length).toBe(20)
  })

  it('shows no Show N more control at or under the cap', () => {
    render(mixed)
    expect(screen.getAllByRole('listitem')).toHaveLength(3)
    expect(screen.queryByRole('button', { name: /^Show / })).toBeNull()
  })

  it('shows the depth caveat above the closed not-detected list', () => {
    render(shallow)
    const caveat = shallow.view.not_detected_caveat as string
    const text = screen.getByText(caveat)
    const toggle = screen.getByRole('button', { name: `Not Detected (${shallow.view.watched.length})` })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    // The caveat comes first in the document, and no not-detected card is mounted.
    expect(text.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // Visible: not hidden, not in a list or a closed region.
    expect(text).toBeVisible()
    expect(text.closest('.mantine-VisuallyHidden-root, [hidden], [aria-hidden="true"], ul')).toBeNull()
    expect(screen.queryAllByRole('listitem')).toEqual([])
    for (const w of shallow.view.watched) expect(screen.queryByText(w.name)).toBeNull()
  })

  it('mounts not-detected cards only when opened and removes them when closed', async () => {
    render(mixed)
    const undetected = mixed.view.watched.filter((w) => !w.detected)
    const toggle = screen.getByRole('button', { name: `Not Detected (${undetected.length})` })
    expect(screen.queryByText(undetected[0].name)).toBeNull()
    expect(names()).toEqual(mixed.view.watched.filter((w) => w.detected).map((w) => w.name))
    await userEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    for (const w of undetected) expect(screen.getByRole('heading', { name: w.name })).toBeInTheDocument()
    await userEvent.click(toggle)
    for (const w of undetected) expect(screen.queryByText(w.name)).toBeNull()
  })

  it("says the watchlist is empty in Dash's words when it has no entries", () => {
    const view = { ...mixed.view, watched: [], watched_detected: 0, watched_total: 0 }
    renderWithProviders(<WatchedSection view={view} filters={mixed.filters} stale={null} />)
    expect(screen.getByRole('heading', { name: 'Watched Organisms' })).toBeInTheDocument()
    expect(screen.getByText('No Watched Organisms')).toBeInTheDocument()
    expect(screen.getByText('Add species to the watchlist in the Watchlist tab of the current interface.')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/Preparation/)
    expect(screen.queryByText('0/0')).toBeNull()
  })

  it('does not call a sample with entries but no detections an empty watchlist', () => {
    const view = { ...mixed.view, watched: mixed.view.watched.map((w) => ({ ...w, detected: false })), watched_detected: 0 }
    renderWithProviders(<WatchedSection view={view} filters={mixed.filters} stale={null} />)
    expect(screen.queryByText('No Watched Organisms')).toBeNull()
    expect(screen.getByRole('button', { name: `Not Detected (${view.watched_total})` })).toBeInTheDocument()
  })

  it('shows no empty-watchlist sentence when the watchlist failed to load', () => {
    const view = { ...mixed.view, watched: [], watched_detected: 0, watched_total: 0, watchlist_failed: true }
    renderWithProviders(<WatchedSection view={view} filters={mixed.filters} stale={null} />)
    expect(screen.queryByText('No Watched Organisms')).toBeNull()
    expect(screen.queryByText(/Add species/)).toBeNull()
    expect(screen.queryByText('0/0')).toBeNull()
  })

  it("carries the API's BLAST legend in the information tooltip", () => {
    render(mixed)
    const info = screen.getByRole('img', { name: 'BLAST validation information' })
    expect(info).toHaveAttribute('title',
      `When BLAST validation is enabled, watched species are verified against reference genomes. ${mixed.filters.validation_legend}`)
    expect(info).toHaveAttribute('tabindex', '0')
    // Worded by badge label: no colour is named, because the badges use none.
    expect(mixed.filters.validation_legend).toBe('BLAST Verified = 80%+ of reads verified, Partial Match = 50-80%, Low Match = below 50%; under 10 verified reads or 90% identity, Partial Match at most')
  })

  it('says the sample is not measured and lists nothing', () => {
    const body = fixture('organisms', 'not_measured')
    render(body)
    expect(screen.getByText(body.view.title)).toBeInTheDocument()
    expect(screen.getByText(body.view.message)).toBeInTheDocument()
    expect(screen.queryByText(/0\/\d/)).toBeNull()
    // Neither a zero count nor an empty-watchlist sentence.
    expect(screen.queryByText(/^0$/)).toBeNull()
    expect(document.body.textContent).not.toMatch(/No watched organisms|empty|watchlist|\b0 /i)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.queryAllByRole('listitem')).toEqual([])
    expect(screen.queryByText(/Detected \(/)).toBeNull()
  })

  it('renders every non-ok state by its title and message', () => {
    for (const name of ['no_results', 'no_output', 'error']) {
      const body = fixture('organisms', name)
      const { unmount } = render(body)
      expect(screen.getByText(body.view.title)).toBeInTheDocument()
      expect(screen.getByText(body.view.message)).toBeInTheDocument()
      expect(screen.queryAllByRole('listitem')).toEqual([])
      unmount()
    }
  })

  it('keeps its tone and says Not current when the query is stale', () => {
    const at = new Date(2026, 10, 28, 10, 20, 30).getTime()
    const { container } = render(mixed, { receivedAt: at })
    const marks = container.querySelectorAll('[data-stale-mark]')
    expect(marks).toHaveLength(1)
    expect(marks[0]).toHaveTextContent(/^Not current, received 10:20:30$/)
    expect(container.querySelector('li[data-tone="danger"]')).not.toBeNull()
    expect(screen.getByRole('heading', { name: 'Detected (3)' })).toBeInTheDocument()
  })

  it('mounts roughly the visible set for a 129-entry watchlist', () => {
    const { container } = render(many)
    expect(container.querySelectorAll('li').length).toBe(many.filters.card_cap)
    expect(many.view.watched.length).toBe(129)
  })

  it('has no accessibility violations in its ok, opened and not-measured states', async () => {
    const a = render(mixed)
    await act(async () => { await userEvent.click(screen.getByRole('button', { name: /^Not Detected/ })) })
    expect(within(a.container).getAllByRole('listitem').length).toBe(9)
    expect(await axeViolations(a.container)).toEqual([])
    a.unmount()
    const b = render(fixture('organisms', 'not_measured'))
    expect(await axeViolations(b.container)).toEqual([])
    b.unmount()
    const c = render(shallow)
    expect(await axeViolations(c.container)).toEqual([])
  })
})
