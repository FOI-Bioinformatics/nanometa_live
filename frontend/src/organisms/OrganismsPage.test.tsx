import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  }
}

const all = fixture('organisms', 'all_samples')

describe('OrganismsPage', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('renders the sections in order for the all-samples fixture', async () => {
    const withNotes = { ...all, view: { ...all.view, notes: ['A note of the view.'] } }
    await renderApp({ url: '/organisms', answers: answers({ '/organisms': () => Response.json(withNotes) }) })
    await screen.findByRole('heading', { name: 'Organism Analysis Summary' })
    const main = screen.getByRole('main')
    const order = [
      main.querySelector('.nm-org-notes'),
      main.querySelector('[data-watched-banner]'),
      within(main).getByRole('group', { name: 'Age of the last data of each sample' }),
      within(main).getByRole('heading', { name: 'Organism Analysis Summary' }),
      within(main).getByRole('heading', { name: 'Organism Results' }),
      within(main).getByRole('button', { name: 'Export' }),
      within(main).getByRole('heading', { name: 'Watched Organisms' }),
      within(main).getByRole('heading', { name: 'Top Organisms Found' }),
      within(main).getByRole('heading', { name: 'Advanced Filters (Optional)' }),
      within(main).getByRole('heading', { name: 'Detailed Data Table (Advanced)' }),
    ]
    order.forEach((el, i) => expect(el, `section ${i}`).not.toBeNull())
    for (let i = 1; i < order.length; i += 1) {
      const before = order[i - 1] as Element
      const after = order[i] as Element
      expect(before.compareDocumentPosition(after) & Node.DOCUMENT_POSITION_FOLLOWING, `section ${i}`).toBeTruthy()
    }
    // The count of Organism Results is the number of selected rows (default filters).
    const results = within(main).getByRole('heading', { name: 'Organism Results' })
    expect(within(results.parentElement as HTMLElement).getByText('10')).toBeInTheDocument()
  })

  it('applies the filters of the URL to the loaded rows without another request', async () => {
    const fetched: string[] = []
    const spy = (path: string, body: unknown) => () => { fetched.push(path); return Response.json(body) }
    await renderApp({ url: '/organisms?top=5', answers: answers({ '/organisms': spy('/organisms', all) }) })
    const results = await screen.findByRole('heading', { name: 'Organism Results' })
    expect(within(results.parentElement as HTMLElement).getByText('5')).toBeInTheDocument()
    const before = fetched.length
    await userEvent.click(screen.getByRole('checkbox', { name: 'Family' }))
    expect(fetched.length).toBe(before)
  })

  it("an unknown sample shows the server's sentence and a link to All Samples", async () => {
    const detail = 'No sample named "nope" in the current results.'
    await renderApp({
      url: '/organisms?sample=nope&top=20',
      answers: answers({ '/samples/nope/organisms': () => Response.json({ detail }, { status: 404 }) }),
    })
    expect(await screen.findByText(detail)).toBeInTheDocument()
    const link = screen.getByRole('link', { name: 'Show All Samples' })
    expect(link.getAttribute('href')).toBe('/v2/organisms?top=20')
  })

  it("marks the view not current when a refetch fails and keeps the sample's own rows", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.setSystemTime(new Date(2026, 10, 28, 9, 30, 0))
    let healthy = true
    const one = fixture('organisms', 'one_sample')
    const { client } = await renderApp({
      url: '/organisms?sample=barcode02',
      answers: answers({
        '/samples/barcode02/organisms': () => (healthy ? Response.json(one) : new Response('no', { status: 500 })),
      }),
    })
    await screen.findByRole('heading', { name: 'Organism Analysis Summary' })
    expect(screen.queryByText('Not current')).toBeNull()
    healthy = false
    await act(async () => { void client.invalidateQueries() })
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    expect(document.querySelector('[data-stale-mark]')).toHaveTextContent(/Not current, received 09:30:\d\d/)
    expect(screen.getByRole('heading', { name: 'Organism Analysis Summary' })).toBeInTheDocument()
    const genus = one.view.rows.find((r) => r.rank === 'G') as (typeof one.view.rows)[number]
    expect(screen.getByText(genus.name, { selector: 'td' })).toBeInTheDocument()
  })

  it("names the first selected row as the most abundant organism", async () => {
    await renderApp({ url: '/organisms?ranks=F', answers: answers({ '/organisms': () => Response.json(all) }) })
    await screen.findByRole('heading', { name: 'Organism Analysis Summary' })
    const first = all.view.rows.find((r) => r.rank === 'F') as (typeof all.view.rows)[number]
    const tile = screen.getByText('Most Abundant:').closest('div') as HTMLElement
    expect(within(tile).getByText(first.name)).toBeInTheDocument()
    expect(within(tile).getByText(`(${first.abundance_text})`)).toBeInTheDocument()
  })

  it("lists every selected row in the table, watched ones included, 25 to a page", async () => {
    await renderApp({ url: '/organisms?top=100&min=0', answers: answers({ '/organisms': () => Response.json(all) }) })
    const table = await screen.findByRole('table')
    const selected = all.view.rows.filter((r) => ['S', 'G'].includes(r.rank)).slice(0, 100)
    const watched = selected.find((r) => r.watched) as (typeof all.view.rows)[number]
    expect(within(table).getAllByRole('row')).toHaveLength(1 + Math.min(25, selected.length))
    expect(selected.indexOf(watched)).toBeLessThan(25)
    expect(within(table).getByText(watched.name)).toBeInTheDocument()
  })

  it('states a watchlist that failed to load and shows no empty-watchlist sentence', async () => {
    const note = 'The watchlist could not be loaded: watchlists/x.yaml is unreadable'
    const body = {
      ...all,
      view: { ...all.view, watched: [], watched_detected: 0, watched_total: 0, watched_banner: null, notes: [note], watchlist_failed: true },
    }
    await renderApp({ url: '/organisms', answers: answers({ '/organisms': () => Response.json(body) }) })
    expect(await screen.findByText(note)).toBeInTheDocument()
    expect(screen.queryByText('No Watched Organisms')).toBeNull()
    expect(screen.queryByText(/Add species/)).toBeNull()
  })

  it('shows the Results heading over the sections it introduces', async () => {
    await renderApp({ url: '/organisms', answers: answers({ '/organisms': () => Response.json(all) }) })
    const results = await screen.findByRole('region', { name: 'Organism Results' })
    expect(within(results).getByRole('button', { name: 'Export' })).toBeInTheDocument()
    expect(within(results).getByRole('heading', { name: 'Watched Organisms' })).toBeInTheDocument()
    expect(within(results).getByRole('heading', { name: 'Top Organisms Found' })).toBeInTheDocument()
  })

  it('disables the export while the view is not current', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.setSystemTime(new Date(2026, 10, 28, 9, 30, 0))
    let healthy = true
    const { client } = await renderApp({
      url: '/organisms',
      answers: answers({ '/organisms': () => (healthy ? Response.json(all) : new Response('no', { status: 500 })) }),
    })
    await screen.findByRole('heading', { name: 'Organism Analysis Summary' })
    healthy = false
    await act(async () => { void client.invalidateQueries() })
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    await userEvent.click(screen.getByRole('button', { name: 'Export' }))
    expect(screen.queryAllByRole('link', { name: /Export/ })).toEqual([])
    expect(screen.getByRole('button', { name: 'Export Data (CSV)' }).getAttribute('title')).toMatch(/^Not current, received 09:30:\d\d$/)
  })

  it('shows the loading skeleton for a sample not yet loaded', async () => {
    await renderApp({
      url: '/organisms?sample=barcode02',
      answers: answers({ '/samples/barcode02/organisms': () => new Promise<Response>(() => {}) }),
    })
    const main = screen.getByRole('main')
    expect(main.querySelector('[data-skeleton]')).not.toBeNull()
    expect(screen.queryByRole('heading', { name: 'Organism Results' })).toBeNull()
  })

  it('shows a view without rows in its own words and offers no cards, filters or table', async () => {
    const body = fixture('organisms', 'not_measured')
    await renderApp({ url: '/organisms', answers: answers({ '/organisms': () => Response.json(body) }) })
    expect((await screen.findAllByText(body.view.title)).length).toBeGreaterThan(0)
    expect(screen.queryByRole('heading', { name: 'Top Organisms Found' })).toBeNull()
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.queryByRole('checkbox')).toBeNull()
  })
})
