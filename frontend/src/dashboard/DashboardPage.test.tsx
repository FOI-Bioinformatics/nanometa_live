import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

function answers(alerts = 'mixed_tiers', samples = 'ninety_six', verdict = 'action_required',
  table = 'ninety_six', notices = 'pathogens_capped'): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', verdict)),
    '/samples': () => Response.json(fixture('samples', samples)),
    '/alerts': () => Response.json(fixture('alerts', alerts)),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    '/dashboard': () => Response.json(fixture('dashboard', 'all_samples')),
    '/samples/barcode05/dashboard': () => Response.json(fixture('dashboard', 'no_output')),
    '/dashboard/samples': () => Response.json(fixture('dashboard_samples', table)),
    '/run/notices': () => Response.json(fixture('notices', notices)),
  }
}

const requested = () => (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) => String(c[0]))
const main = () => screen.getByRole('main')
const banner = () => screen.getByRole('region', { name: 'Verdict for all samples' })
const panel = () => screen.getByRole('region', { name: 'Alerts' })

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
}

describe('DashboardPage', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('makes one request per route on first load, eight routes in all', async () => {
    await renderApp({ answers: answers() })
    await screen.findByRole('heading', { level: 2, name: 'ACTION REQUIRED' })
    await screen.findByRole('listbox', { name: 'Samples' })
    await screen.findByRole('region', { name: 'Alerts' })
    await screen.findByText('Sequences Analyzed', { selector: '.nm-tile-label' })
    await screen.findByRole('table')
    await settle()
    expect(requested().length).toBeLessThanOrEqual(8)
    expect(new Set(requested()).size).toBe(requested().length)    // nothing asked twice
  })

  it('places the parts in the order of the current interface', async () => {
    const page = answers()
    await renderApp({ answers: { ...page, '/dashboard': () => Response.json(fixture('dashboard', 'waiting_for_first_batch')) } })
    await screen.findByRole('table')
    const waiting = await screen.findByText('Pipeline running. Waiting for first batch.')
    const order = [
      banner(),
      waiting,
      panel(),
      main().querySelector('[data-freshness]') as Element,
      screen.getByRole('region', { name: 'Figures' }),
      screen.getByRole('region', { name: 'Sample Details' }),
      screen.getByRole('region', { name: /System Alerts/ }),
      screen.getByRole('region', { name: 'Samples' }),
    ]
    order.forEach((el, i) => expect(el, `part ${i}`).not.toBeNull())
    for (let i = 1; i < order.length; i++) {
      expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING, `part ${i}`).toBeTruthy()
    }
  })

  it('puts the banner, the alert panel and the sample list in the main landmark, headings in order', async () => {
    await renderApp({ answers: answers() })
    await screen.findByRole('listbox', { name: 'Samples' })
    await screen.findByRole('region', { name: 'Alerts' })
    expect(within(main()).getByRole('heading', { level: 1, name: 'Dashboard' })).toBeInTheDocument()
    const levels = within(main()).getAllByRole('heading').map((h) => Number(h.tagName.slice(1)))
    expect(levels[0]).toBe(1)
    for (let i = 1; i < levels.length; i++) expect(levels[i] - levels[i - 1]).toBeLessThanOrEqual(1)
    const order = [banner(), panel(), screen.getByRole('region', { name: 'Samples' })]
    for (let i = 1; i < order.length; i++) {
      expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    }
  })

  it.each(index.alerts)('skips no heading level with the %s alert panel', async (name) => {
    await renderApp({ answers: answers(name) })
    await screen.findByRole('listbox', { name: 'Samples' })
    if (fixture('alerts', name).panel.cards.length > 0 || fixture('alerts', name).panel.error) {
      await screen.findByRole('region', { name: 'Alerts' })
    }
    const levels = within(main()).getAllByRole('heading').map((h) => Number(h.tagName.slice(1)))
    expect(levels[0]).toBe(1)
    for (let i = 1; i < levels.length; i++) expect(levels[i] - levels[i - 1], levels.join(',')).toBeLessThanOrEqual(1)
  })

  it('skips no heading level with one card, several cards, or watched cards only', async () => {
    const base = fixture('alerts', 'mixed_tiers')
    const [critical, high, watched] = base.panel.cards
    const panels = {
      oneCritical: { ...base.panel, cards: [critical], total: 1, critical_count: 1, high_count: 0, watched_count: 0 },
      oneHigh: { ...base.panel, cards: [high], total: 1, critical_count: 0, high_count: 1, watched_count: 0 },
      oneWatched: { ...base.panel, cards: [watched], total: 1, critical_count: 0, high_count: 0, watched_count: 1 },
      watchedOnly: { ...base.panel, cards: [watched, { ...watched, taxid: 7, attribution_taxid: 7, name: 'Other' }],
        total: 2, critical_count: 0, high_count: 0, watched_count: 2 },
    }
    for (const [label, panel] of Object.entries(panels)) {
      const page = answers()
      const { unmount } = await renderApp({ answers: { ...page, '/alerts': () => Response.json({ ...base, panel }) } })
      await screen.findByRole('region', { name: 'Alerts' })
      const levels = within(main()).getAllByRole('heading').map((h) => Number(h.tagName.slice(1)))
      for (let i = 1; i < levels.length; i++) expect(levels[i] - levels[i - 1], `${label}: ${levels.join(',')}`).toBeLessThanOrEqual(1)
      unmount()
    }
  })

  it('does not change the banner or the alert panel when a sample is selected, and the figures follow it', async () => {
    const { router } = await renderApp({ answers: answers() })
    await screen.findByRole('heading', { level: 2, name: 'ACTION REQUIRED' })
    const list = await screen.findByRole('listbox', { name: 'Samples' })
    await screen.findByRole('region', { name: 'Alerts' })
    await settle()
    const before = { banner: banner().textContent, panel: panel().textContent, requests: requested().length }
    await userEvent.click(within(list).getByRole('option', { name: /^barcode05\b/ }))
    await settle()
    expect(router.state.location.search).toEqual({ sample: 'barcode05' })
    expect(banner().textContent).toBe(before.banner)
    expect(panel().textContent).toBe(before.panel)
    // The one new request is the selected sample's figures.
    expect(requested().slice(before.requests)).toEqual(['/api/v1/samples/barcode05/dashboard'])
    expect(await screen.findByText(fixture('dashboard', 'no_output').view.message)).toBeInTheDocument()
  })

  it('says more of the dashboard is in the current interface, with a link to /', async () => {
    await renderApp({ answers: answers() })
    const foot = await within(main()).findByText(/More of the dashboard is in the/)
    expect(foot.textContent).toBe('More of the dashboard is in the current interface.')
    const link = within(foot).getByRole('link', { name: 'current interface' })
    expect(link.getAttribute('href')).toBe('/')
  })

  it('stays within 3,000 DOM elements at 96 samples and 129 hits', async () => {
    await renderApp({ answers: answers('capped_129', 'ninety_six', 'action_required_many') })
    await screen.findByRole('heading', { level: 2, name: 'ACTION REQUIRED' })
    await screen.findByRole('listbox', { name: 'Samples' })
    await screen.findByTestId('alert-overflow')
    await screen.findByRole('table')
    await screen.findByTestId('notices-hidden')
    await settle()
    const count = document.body.querySelectorAll('*').length
    expect(count).toBeLessThanOrEqual(3000)
  })

  it('marks a lost connection once per part: prominent on the banner and the panel, compact on the sample list', async () => {
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      let healthy = true
      const page = answers('capped_129', 'ninety_six')
      const all = { epoch: 7, taxid: 100000, samples: fixture('alerts', 'capped_129').panel.cards[0].samples }
      await renderApp({ answers: {
        ...page,
        '/alerts/100000/samples': () => Response.json(all),
        '/health': () => (healthy ? page['/health']() : new Response('no', { status: 503 })),
      } })
      await screen.findByRole('listbox', { name: 'Samples' })
      await screen.findByRole('region', { name: 'Alerts' })
      // Open one card's full sample list before the connection is lost.
      await userEvent.click(within(panel()).getAllByRole('button', { name: '+91 more' })[0])
      await screen.findByRole('region', { name: /All 5 samples/ })
      expect(main().querySelectorAll('[data-stale-mark]')).toHaveLength(0)
      healthy = false
      await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
      expect(screen.getByText(/Connection to the server lost/)).toBeInTheDocument()
      const marks = [...main().querySelectorAll<HTMLElement>('[data-stale-mark]')]
      const where = (m: HTMLElement) =>
        banner().contains(m) ? 'banner' : panel().contains(m) ? 'alerts'
          : screen.getByRole('region', { name: 'Samples' }).contains(m) ? 'samples' : 'elsewhere'
      const region = (name: string | RegExp) => screen.getByRole('region', { name })
      const part = (m: HTMLElement) => {
        const w = where(m)
        if (w !== 'elsewhere') return w
        if (main().querySelector('.nm-freshness-row')?.contains(m)) return 'freshness'
        return region('Figures').contains(m) ? 'figures' : region('Sample Details').contains(m) ? 'table'
          : region(/System Alerts/).contains(m) ? 'notices' : 'elsewhere'
      }
      expect(marks.map((m) => [part(m), m.getAttribute('data-size')])).toEqual([
        // The Run Time figure reads the run status, a query of its own, and marks itself compact.
        ['banner', 'lg'], ['alerts', 'md'], ['freshness', 'compact'], ['figures', 'md'], ['figures', 'compact'],
        ['table', 'md'], ['notices', 'md'], ['samples', 'compact']])
      // The panel's mark sits above its cards, not on any of them.
      const firstCard = within(panel()).getAllByRole('listitem', { name: /./ })[0]
      expect(marks[1].compareDocumentPosition(firstCard) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
      // The opened sample list inside a card adds no mark of its own.
      expect(screen.getByRole('region', { name: /All 5 samples/ })).toBeInTheDocument()
      expect(within(panel()).getAllByRole('listitem', { name: /./ }).every((li) => li.querySelector('[data-stale-mark]') === null)).toBe(true)
    } finally {
      vi.useRealTimers()
    }
  })
})
