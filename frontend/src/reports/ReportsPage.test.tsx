import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { reportsFrameKey } from './frameKey'
import { ReportsPage } from './ReportsPage'

const batch = fixture('reports', 'batch_run')
const live = fixture('reports', 'realtime_run')
const failed = fixture('reports', 'response_failed')
const fail = () => new Response('no', { status: 500 })

/** A real-time run whose MultiQC report exists: every part of the page has something to show. */
const everything = {
  ...live,
  view: { ...live.view!, pipeline_reports: batch.view!.pipeline_reports, multiqc_key: batch.view!.multiqc_key },
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

const headings = () => screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)

describe('ReportsPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('shows, in order, live performance, standardized abundance, assembly, pipeline reports and MultiQC', async () => {
    await renderWithData(<ReportsPage />, { answers: { '/reports': () => Response.json(everything) } })
    await screen.findByRole('region', { name: 'Assembly' })
    expect(screen.getByRole('heading', { level: 1, name: 'Reports' })).toBeInTheDocument()
    expect(headings()).toEqual([
      'Live Performance (realtime run)',
      `Standardized abundance (taxpasta) - ${live.view!.taxpasta!.summary}`,
      'Assembly',
      'Pipeline Reports',
      'MultiQC (embedded)',
    ])
  })

  it('a batch run has no Live Performance card and no abundance table', async () => {
    await renderWithData(<ReportsPage />, { answers: { '/reports': () => Response.json(batch) } })
    await screen.findByRole('region', { name: 'Assembly' })
    expect(headings()).toEqual(['Assembly', 'Pipeline Reports', 'MultiQC (embedded)'])
    expect(screen.queryByText(/Live Performance/)).toBeNull()
  })

  it('the abundance table lists the taxa by name with a column per sample', async () => {
    await renderWithData(<ReportsPage />, { answers: { '/reports': () => Response.json(live) } })
    const region = await screen.findByRole('region', { name: /^Standardized abundance/ })
    const table = within(region).getByRole('table')
    const t = live.view!.taxpasta!
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Taxon', 'Total', ...t.samples])
    const row = within(table).getAllByRole('row')[1]
    expect(within(row).getByRole('rowheader').textContent).toBe(t.taxa[0].name)
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['3,566', '3,554', '12'])
  })

  it("states the server's sentence when the page could not be built", async () => {
    await renderWithData(<ReportsPage />, { answers: { '/reports': () => Response.json(failed) } })
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(failed.error as string)
    expect(screen.queryByRole('region', { name: 'Assembly' })).toBeNull()
  })

  it('shows a skeleton until the first answer, and an error with Retry when there is none', async () => {
    let calls = 0
    const { container } = await renderWithData(<ReportsPage />, {
      answers: { '/reports': () => (++calls > 3 ? Response.json(batch) : fail()) },
    })
    expect(container.querySelector('[data-skeleton]')).not.toBeNull()
    await advance(10_000)
    expect(screen.getByText('The Reports page could not be loaded')).toBeInTheDocument()
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await advance(0)
    expect(screen.getByRole('region', { name: 'Assembly' })).toBeInTheDocument()
  })

  it('keeps the last page with a mark giving the time it was received when a refetch failed', async () => {
    vi.setSystemTime(new Date(2026, 10, 29, 9, 5, 7))
    let ok = true
    const { client, container } = await renderWithData(<ReportsPage />, {
      answers: { '/reports': () => (ok ? Response.json(batch) : fail()) },
    })
    await screen.findByRole('region', { name: 'Assembly' })
    ok = false
    await act(async () => {
      void client.invalidateQueries()
    })
    await advance(10_000)
    const marks = container.querySelectorAll('[data-stale-mark]')
    expect(marks).toHaveLength(1)
    expect(marks[0]).toHaveTextContent(/^Not current, received 09:05:07$/)
    expect(screen.getByRole('region', { name: 'Assembly' })).toBeInTheDocument()
  })

  it('covers the whole run: the selected sample changes no request', async () => {
    const { router } = await renderWithData(<ReportsPage />, {
      url: '/reports?sample=barcode01',
      answers: { '/reports': () => Response.json(batch) },
    })
    await screen.findByRole('region', { name: 'Assembly' })
    expect(router.state.location.search).toEqual({ sample: 'barcode01' })
    const requests = vi.mocked(fetch).mock.calls.map((c) => String(c[0]))
    expect(requests.filter((u) => u.includes('/reports'))).toEqual(['/api/v1/reports'])
  })
})

/** `batch` with the MultiQC entry's content stamp set to `stamp`. */
const withStamp = (body: typeof batch, stamp: string) => ({
  ...body,
  view: {
    ...body.view!,
    pipeline_reports: body.view!.pipeline_reports.map((r) =>
      r.key === body.view!.multiqc_key ? { ...r, content_stamp: stamp } : r),
  },
})

describe('reportsFrameKey', () => {
  it('differs when the results folder or the MultiQC stamp does, and only then', () => {
    const view = withStamp(batch, 's1').view
    const key = reportsFrameKey('/r/a', view)
    expect(reportsFrameKey('/r/a', withStamp(batch, 's1').view)).toBe(key)
    expect(reportsFrameKey('/r/b', view)).not.toBe(key)
    expect(reportsFrameKey('/r/a', withStamp(batch, 's2').view)).not.toBe(key)
  })
})

describe('the embedded MultiQC frame', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('is loaded again for a new stamp or folder, not for a new epoch alone', async () => {
    // The epoch moves on every results change and multiqc/ is not watched:
    // keyed on the epoch, the frame downloaded the report again on each
    // change and kept the old document after MultiQC rewrote it.
    let body = { ...withStamp(batch, 's1'), epoch: 7, results_dir: '/r/a' }
    const { client, container } = await renderWithData(<ReportsPage />, {
      answers: { '/reports': () => Response.json(body) },
    })
    await screen.findByRole('region', { name: 'MultiQC (embedded)' })
    const frame = () => container.querySelector('iframe') as HTMLIFrameElement
    const refetch = async (next: typeof body) => {
      body = next
      await act(async () => {
        await client.invalidateQueries()
      })
      await advance(0)
    }
    const first = frame()
    await refetch({ ...body, epoch: 8 })
    expect(frame()).toBe(first)
    await refetch({ ...body, epoch: 9 })
    expect(frame()).toBe(first)
    await refetch({ ...withStamp(batch, 's2'), epoch: 9, results_dir: '/r/a' })
    const second = frame()
    expect(second).not.toBe(first)
    await refetch({ ...body, results_dir: '/r/b' })
    expect(frame()).not.toBe(second)
  })
})

describe('the Reports route', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('the navigation links the Reports page, which loads at /v2/reports', async () => {
    await renderApp({
      url: '/reports?sample=barcode01',
      answers: {
        '/reports': () => Response.json(batch),
        '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
        '/verdict': () => Response.json(fixture('verdict', 'action_required')),
        '/samples': () => Response.json(fixture('samples', 'two')),
        '/alerts': () => Response.json(fixture('alerts', 'empty')),
        '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
        '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
      },
    })
    const main = screen.getByRole('main')
    expect(await within(main).findByRole('region', { name: 'Assembly' })).toBeInTheDocument()
    expect(within(main).getByRole('heading', { level: 1, name: 'Reports' })).toBeInTheDocument()
    const link = within(screen.getByRole('navigation')).getByRole('link', { name: 'Reports' })
    // The shared view state travels with the link; the page itself ignores the sample.
    expect(link.getAttribute('href')).toBe('/v2/reports?sample=barcode01')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(within(screen.getByRole('navigation')).queryByRole('button', { name: /^Reports/ })).toBeNull()
  })
})
