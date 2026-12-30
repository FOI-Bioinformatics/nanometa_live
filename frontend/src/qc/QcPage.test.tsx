import { act, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    // The Sample Breakdown holds no rows here, so its figures cannot be read as the view's.
    '/qc/samples': () => Response.json(fixture('qc_samples', 'empty')),
    ...extra,
  }
}

const all = fixture('qc', 'all_samples')
const one = fixture('qc', 'chopper')
const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

describe('QcPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('renders the parts in the order of the current interface', async () => {
    await renderApp({ url: '/qc', answers: answers({ '/qc': () => Response.json(all) }) })
    expect(await within(main()).findByRole('group', { name: 'Processing stages' })).toBeInTheDocument()
    expect(within(main()).getByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    const order = [...main().querySelectorAll('[data-qc-part]')].map((el) => el.getAttribute('data-qc-part'))
    expect(order).toEqual(['strip', 'guidance', 'cards', 'export', 'table', 'charts', 'technical', 'help'])
  })

  it('the export link is the export route of the selected sample', async () => {
    const { unmount } = await renderApp({ url: '/qc', answers: answers({ '/qc': () => Response.json(all) }) })
    const link = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(link.getAttribute('href')).toBe('/api/v1/qc/export')
    expect(link).toHaveAttribute('download')
    unmount()
    await renderApp({
      url: '/qc?sample=bar%20code%2F1',
      answers: answers({ '/samples/bar%20code%2F1/qc': () => Response.json(one) }),
    })
    const named = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(named.getAttribute('href')).toBe('/api/v1/samples/bar%20code%2F1/qc/export')
  })

  it('each part shows a loading state until its answer arrives', async () => {
    const pending = () => new Promise<Response>(() => {})
    await renderApp({ url: '/qc', answers: answers({ '/qc': pending, '/qc/samples': pending, '/qc/charts': pending }) })
    await within(main()).findByRole('heading', { level: 1, name: WORDS.page })
    // The strip, the guidance and the cards share the view's query: one skeleton stands for them.
    const view = main().querySelector('[data-qc-part="export"]')?.previousElementSibling as HTMLElement
    expect(view.matches('[data-skeleton]') || view.querySelector('[data-skeleton]') !== null).toBe(true)
    expect(main().querySelector('[data-qc-part="strip"]')).toBeNull()
    expect(main().querySelector('[data-qc-part="table"] [data-skeleton]')).not.toBeNull()
    const charts = main().querySelector('[data-qc-part="charts"]') as HTMLElement
    expect(charts.querySelector('[data-skeleton]')).toBeNull()
    await act(async () => {
      within(charts).getByRole('button', { name: WORDS.chartsTitle }).click()
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(charts.querySelector('[data-skeleton]')).not.toBeNull()
    expect(charts.querySelector('[data-qc-chart]')).toBeNull()
  })

  it("a failed view request states its error once", async () => {
    await renderApp({
      url: '/qc',
      answers: answers({ '/qc': () => Response.json({ detail: 'boom' }, { status: 500 }) }),
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)        // the query's two retries
    })
    expect(await within(main()).findByText(OWN_WORDS.qcError)).toBeInTheDocument()
    expect(within(main()).getAllByText(OWN_WORDS.qcError)).toHaveLength(1)
    expect(within(main()).getAllByRole('button', { name: /Retry/ })).toHaveLength(1)
  })

  it('the export link is disabled while the page is not current', async () => {
    const a = answers({ '/qc': () => Response.json(all) })
    await renderApp({ url: '/qc', answers: a })
    const link = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(link.getAttribute('href')).toBe('/api/v1/qc/export')
    // A refetch that fails leaves the view on screen, marked not current.
    a['/qc'] = () => Response.json({ detail: 'boom' }, { status: 500 })
    await emit('run.status')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(within(main()).queryByRole('link', { name: WORDS.exportReport })).toBeNull()
    const off = within(main()).getByRole('button', { name: WORDS.exportReport })
    expect(off).toHaveAttribute('aria-disabled', 'true')
    expect(off.getAttribute('title')).toMatch(/^Not current, received /)
    expect(off).toHaveAccessibleDescription(off.getAttribute('title') as string)
    // When the view is current again, the link returns.
    a['/qc'] = () => Response.json(all)
    await emit('run.status')
    expect(await within(main()).findByRole('link', { name: WORDS.exportReport })).toBeInTheDocument()
  })

  it('the table and the charts do not follow the selected sample or the run status', async () => {
    const { router } = await renderApp({
      url: '/qc?sample=barcode01',
      answers: answers({
        '/samples/barcode01/qc': () => Response.json(one),
        '/samples/barcode02/qc': () => Response.json(one),
        '/qc/samples': () => Response.json(fixture('qc_samples', 'every_status')),
      }),
    })
    await within(main()).findByRole('heading', { name: WORDS.breakdownTitle })
    expect(count('/api/v1/qc/samples')).toBe(1)
    expect(count('/api/v1/qc/charts')).toBe(0)
    await act(async () => {
      await router.navigate({ to: '/qc', search: { sample: 'barcode02' } })
    })
    await emit('run.status')
    expect(within(main()).getByRole('heading', { name: WORDS.breakdownTitle })).toBeInTheDocument()
    expect(count('/api/v1/qc/samples')).toBe(1)
    await emit('results.changed')
    expect(count('/api/v1/qc/samples')).toBe(2)
  })

  it('each state shows its title and message', async () => {
    for (const name of ['no_results', 'no_output', 'not_measured', 'error', 'response_failed']) {
      const body = fixture('qc', name)
      const { unmount } = await renderApp({ url: '/qc', answers: answers({ '/qc': () => Response.json(body) }) })
      const notice = await within(main()).findByText(body.view.title)
      const box = notice.closest('[data-view-state]') as HTMLElement
      expect(box.getAttribute('data-view-state'), name).toBe(body.view.state)
      expect(box).toHaveTextContent(body.view.message)
      expect(box.getAttribute('role'), name).toBe(body.view.state === 'error' ? 'alert' : null)
      expect(['neutral', 'caution']).toContain(box.getAttribute('data-tone'))
      // A view that is not ok shows no card figures.
      expect(within(main()).queryByRole('region', { name: WORDS.baseQuality }), name).toBeNull()
      // The strip is drawn when the view has one, and waits for data otherwise.
      if (body.view.stage === null) expect(within(main()).getByText(WORDS.waitingForData)).toBeInTheDocument()
      else expect(within(main()).getByRole('group', { name: 'Processing stages' })).toBeInTheDocument()
      unmount()
      vi.mocked(fetch).mockClear()
    }
  })

  it("a new sample starts from loading, not from the previous sample's view", async () => {
    const { router } = await renderApp({
      url: '/qc?sample=barcode01',
      answers: answers({
        '/samples/barcode01/qc': () => Response.json(one),
        '/samples/barcode02/qc': () => new Promise<Response>(() => {}),
      }),
    })
    const cards = await within(main()).findByRole('region', { name: WORDS.baseQuality })
    expect(cards).toBeInTheDocument()
    await act(async () => {
      await router.navigate({ to: '/qc', search: { sample: 'barcode02' } })
    })
    expect(main().querySelector('[data-skeleton]')).not.toBeNull()
    expect(within(main()).queryByRole('region', { name: WORDS.baseQuality })).toBeNull()
    expect(within(main()).queryByText(one.view.stage!.raw.count_text)).toBeNull()
  })

  it('config.changed refetches the QC view', async () => {
    await renderApp({ url: '/qc?sample=barcode01', answers: answers({ '/samples/barcode01/qc': () => Response.json(one) }) })
    await within(main()).findByRole('region', { name: WORDS.baseQuality })
    expect(count('/api/v1/samples/barcode01/qc')).toBe(1)
    await emit('config.changed')
    expect(count('/api/v1/samples/barcode01/qc')).toBe(2)
  })

  it('run.status refetches the QC view', async () => {
    await renderApp({ url: '/qc', answers: answers({ '/qc': () => Response.json(all) }) })
    await within(main()).findByRole('region', { name: WORDS.baseQuality })
    expect(count('/api/v1/qc')).toBe(1)
    await emit('run.status')
    expect(count('/api/v1/qc')).toBe(2)
    await emit('results.changed')
    expect(count('/api/v1/qc')).toBe(3)
    await emit('samples.changed')
    expect(count('/api/v1/qc')).toBe(4)
  })

  it("an unknown sample is the server's sentence with the way back", async () => {
    const detail = 'No sample named "x" in the current results.'
    await renderApp({
      url: '/qc?sample=x',
      answers: answers({ '/samples/x/qc': () => Response.json({ detail }, { status: 404 }) }),
    })
    expect(await within(main()).findByText(detail)).toBeInTheDocument()
    const back = within(main()).getByRole('link', { name: 'Show All Samples' })
    expect(back.getAttribute('href')).toBe('/v2/qc')
    expect(count('/api/v1/samples/x/qc')).toBe(1)
  })

  it('the navigation links the Quality Control page, which loads at /v2/qc', async () => {
    await renderApp({ url: '/qc?sample=barcode01', answers: answers({ '/samples/barcode01/qc': () => Response.json(one) }) })
    const link = within(screen.getByRole('navigation')).getByRole('link', { name: 'Quality Control' })
    expect(link.getAttribute('href')).toBe('/v2/qc?sample=barcode01')
    expect(link).toHaveAttribute('aria-current', 'page')
  })
})
