import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

function answers(alerts = 'mixed_tiers', samples = 'ninety_six', verdict = 'action_required'): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', verdict)),
    '/samples': () => Response.json(fixture('samples', samples)),
    '/alerts': () => Response.json(fixture('alerts', alerts)),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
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

  it('makes at most 6 API requests on first load', async () => {
    await renderApp({ answers: answers() })
    await screen.findByRole('heading', { level: 2, name: 'ACTION REQUIRED' })
    await screen.findByRole('listbox', { name: 'Samples' })
    await screen.findByRole('region', { name: 'Alerts' })
    await settle()
    expect(requested().length).toBeLessThanOrEqual(6)
    expect(new Set(requested()).size).toBe(requested().length)    // nothing asked twice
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

  it('does not change the banner or the alert panel when a sample is selected', async () => {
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
    expect(requested().length).toBe(before.requests)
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
    await settle()
    const count = document.body.querySelectorAll('*').length
    expect(count).toBeLessThanOrEqual(3000)
  })
})
