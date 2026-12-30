import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationCoverageDetailResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

type Detail = ValidationCoverageDetailResponse['detail']
type Series = NonNullable<Detail['depth']>

const populated = fixture('validation_coverage', 'populated')
const wholeGenome = fixture('validation_coverage_detail', 'whole_genome')
// The default result of the populated section: its first entry.
const DETAIL = '/samples/barcode01/validation/1773/coverage'

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    '/validation/coverage': () => Response.json(populated),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const region = () => main().querySelector('[data-val-part="coverage-detail"]') as HTMLElement
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length
const pending = () => new Promise<Response>(() => {})
const plot = (name: string) => region().querySelector(`[data-cov-plot="${name}"]`) as HTMLElement

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

/** A copy of the whole-genome detail with these fields. */
function withDetail(fields: Partial<Detail>, base: ValidationCoverageDetailResponse = wholeGenome): ValidationCoverageDetailResponse {
  return { ...base, detail: { ...base.detail, ...fields } }
}

/** A short depth series with sentinel words. */
function depthSeries(fields: Partial<Series> = {}): Series {
  return {
    x: [0, 100, 200, 300, 400, 500, 600, 700, 800, 900],
    y: [12, 14, 3, 2, 15, 16, 4, 18, 20, 19],
    below: [{ start: 200, end: 300 }, { start: 600, end: 600 }],
    x_range: null,
    title: 'SENTINEL depth title',
    x_label: 'SENTINEL depth x label',
    y_label: 'SENTINEL depth y label',
    threshold_label: 'SENTINEL 10x line',
    below_label: 'SENTINEL below the line',
    below_note: null,
    listed: false,
    table_note: 'SENTINEL depth table note',
    note: null,
    ...fields,
  }
}

/** The style attribute of `el` and of every element inside it. */
function styles(el: HTMLElement): string {
  return [el, ...el.querySelectorAll<HTMLElement>('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('Genome Coverage detail', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it("the depth plot draws Python's series, the below-threshold bands and the threshold line", async () => {
    const body = withDetail({ depth: depthSeries() })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    const depth = plot('depth')
    expect(within(depth).getByRole('heading', { name: 'SENTINEL depth title' })).toBeInTheDocument()
    expect(depth.textContent).toContain('SENTINEL depth y label')
    expect(depth.textContent).toContain('SENTINEL depth x label')
    // One filled line of every point Python sent.
    const line = depth.querySelector('polyline.nm-chart-line') as SVGElement
    expect(line.getAttribute('points')!.trim().split(' ')).toHaveLength(10)
    expect(depth.querySelectorAll('polygon.nm-chart-area')).toHaveLength(1)
    // Each stretch Python marks below the threshold, amber, named in Python's words.
    const bands = depth.querySelectorAll('rect[data-marked]')
    expect(bands).toHaveLength(2)
    for (const band of bands) expect(band.getAttribute('class')).toContain('nm-chart-marked')
    const table = depth.querySelector('table') as HTMLElement
    expect(within(table).getAllByText('SENTINEL below the line')).toHaveLength(2)
    expect(within(depth).getByText('SENTINEL below the line', { selector: '[data-cov-legend] *' })).toBeInTheDocument()
    // The threshold line at the depth applied, labelled by Python.
    const ref = depth.querySelector('line[data-reference="y"]') as SVGElement
    expect(ref).not.toBeNull()
    expect(ref.querySelector('title')?.textContent).toBe('SENTINEL 10x line')
    expect(within(table).getByText('SENTINEL 10x line')).toBeInTheDocument()
    // 5,000 positions are not read as rows: the table holds the bands and the line.
    expect(table.querySelectorAll('tbody tr')).toHaveLength(0)
    expect(region().textContent).toContain(body.detail.reference_text)
  })

  it("an amplicon result is drawn over Python's x-range", async () => {
    const amplicon = fixture('validation_coverage_detail', 'amplicon')
    const range = amplicon.detail.depth!.x_range!
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(amplicon) }) })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    const depth = plot('depth')
    const inside = amplicon.detail.depth!.x.filter((x) => x >= range.start && x <= range.end)
    const line = depth.querySelector('polyline.nm-chart-line') as SVGElement
    expect(line.getAttribute('points')!.trim().split(' ')).toHaveLength(inside.length)
    expect(inside.length).toBeLessThan(amplicon.detail.depth!.x.length)
    expect(depth.textContent).toContain(amplicon.detail.depth!.x_label)
    // Python marks only the stretches of the region shown (C8 of plan 3f Task 8).
    for (const b of amplicon.detail.depth!.below) expect(b.start >= range.start && b.end <= range.end).toBe(true)
    expect(depth.querySelectorAll('rect[data-marked]').length).toBe(amplicon.detail.depth!.below.length)
  })

  it("the cumulative curve and the histogram use Python's titles, labels, mean line and note", async () => {
    const body = withDetail({
      cumulative: {
        ...wholeGenome.detail.cumulative!, title: 'SENTINEL cumulative title', x_label: 'SENTINEL cumulative x',
        y_label: 'SENTINEL cumulative y', note: 'SENTINEL whole genome note',
      },
      histogram_labels: wholeGenome.detail.histogram_labels.map((_l, i) => `SENTINEL bin ${i}`),
      histogram_mean_label: 'SENTINEL mean line',
      histogram_note: 'SENTINEL deeper positions are not shown',
    })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
    await waitFor(() => expect(plot('cumulative')).not.toBeNull())
    const cumulative = plot('cumulative')
    expect(within(cumulative).getByRole('heading', { name: 'SENTINEL cumulative title' })).toBeInTheDocument()
    expect(cumulative.textContent).toContain('SENTINEL cumulative y')
    expect(cumulative.textContent).toContain('SENTINEL cumulative x')
    expect(within(cumulative).getByText('SENTINEL whole genome note')).toBeInTheDocument()
    expect(cumulative.querySelectorAll('tbody tr')).toHaveLength(body.detail.cumulative!.x.length)
    const histogram = plot('histogram')
    expect(within(histogram).getByRole('heading', { name: WORDS.depthHistogramTitle })).toBeInTheDocument()
    expect(histogram.textContent).toContain(WORDS.depthHistogramX)
    expect(histogram.textContent).toContain(WORDS.depthHistogramY)
    expect(histogram.querySelectorAll('rect[data-bar], rect[data-gap]')).toHaveLength(body.detail.histogram_counts.length)
    const table = histogram.querySelector('table') as HTMLElement
    expect(within(table).getByText('SENTINEL bin 0')).toBeInTheDocument()
    expect(within(table).getByText('SENTINEL bin 49')).toBeInTheDocument()
    expect(histogram.querySelector('line[data-marker] title')?.textContent).toContain('SENTINEL mean line')
    // V16: what the bins leave out is stated.
    expect(within(histogram).getByText('SENTINEL deeper positions are not shown')).toBeInTheDocument()
  })

  it("the statistics and the interpretation are Python's, never green or red", async () => {
    const stats = [
      { label: 'SENTINEL covered', value_text: 'SENTINEL 26.0%', tooltip: 'SENTINEL tip one' },
      { label: 'SENTINEL depth', value_text: 'SENTINEL 0.3x', tooltip: 'SENTINEL tip two' },
    ]
    for (const level of ['good', 'partial', 'low', 'none'] as const) {
      const body = withDetail({ stats, interpretation_level: level, interpretation_text: `SENTINEL ${level} sentence` })
      const { unmount } = await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
      const sentence = await within(main()).findByText(`SENTINEL ${level} sentence`)
      const box = sentence.closest('[data-interpretation]') as HTMLElement
      expect(box.getAttribute('data-interpretation'), level).toBe(level)
      expect(box.getAttribute('data-tone'), level).toBe(level === 'good' ? 'neutral' : 'caution')
      expect(box.querySelector('svg'), level).not.toBeNull()
      const figures = region().querySelector('[data-cov-stats]') as HTMLElement
      for (const s of stats) {
        const label = within(figures).getByText(s.label)
        expect(label.closest('[title]')?.getAttribute('title')).toBe(s.tooltip)
        expect(within(figures).getByText(s.value_text)).toBeInTheDocument()
      }
      expect(styles(region()), level).not.toMatch(/tone-(ok|danger)/)
      expect(region().innerHTML.toLowerCase(), level).not.toMatch(/\b(red|green)\b/)
      unmount()
    }
  })

  it('the conserved-region caveat is shown when sent', async () => {
    const body = withDetail({ caveat: 'SENTINEL conserved region caveat' })
    const { unmount } = await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
    const caveat = await within(main()).findByText('SENTINEL conserved region caveat')
    expect(caveat.closest('[data-cov-caveat]')?.getAttribute('data-tone')).toBe('caution')
    unmount()
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(wholeGenome) }) })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    expect(region().querySelector('[data-cov-caveat]')).toBeNull()
  })

  it("filtered and no PAF show Python's sentences and draw no plot", async () => {
    for (const name of ['filtered', 'no_paf', 'error']) {
      const base = fixture('validation_coverage_detail', name)
      const body = withDetail({ message: `SENTINEL ${name} sentence` }, base)
      const { unmount } = await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
      const sentence = await within(main()).findByText(`SENTINEL ${name} sentence`)
      expect(sentence.closest('[data-cov-state]')?.getAttribute('data-cov-state'), name).toBe(base.detail.state)
      expect(region().querySelectorAll('[data-cov-plot]'), name).toHaveLength(0)
      expect(region().querySelector('svg.nm-chart-svg'), name).toBeNull()
      expect(styles(region()), name).not.toMatch(/tone-(ok|danger)/)
      unmount()
    }
  })

  it('a threshold change keeps the plots under Updating', async () => {
    const { router } = await renderApp({
      url: '/validation?tab=coverage',
      answers: answers({
        [DETAIL]: () => Response.json(wholeGenome), [`${DETAIL}?min_mapq=0&depth=20`]: pending,
        '/samples/barcode02/validation/1639/coverage?min_mapq=0&depth=20': pending,
      }),
    })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    const depth = within(main()).getByRole('spinbutton', { name: WORDS.depthLabel })
    await userEvent.clear(depth)
    await userEvent.type(depth, '20')
    await userEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.apply }))
    await waitFor(() => expect((router.state.location.search as Record<string, unknown>).depth).toBe('20'))
    await waitFor(() => expect(count(`/api/v1${DETAIL}?min_mapq=0&depth=20`)).toBe(1))
    // The previous plots stay, marked as being replaced.
    expect(plot('depth')).not.toBeNull()
    expect(region().getAttribute('aria-busy')).toBe('true')
    expect(within(region()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    // Another result starts from loading.
    const organism = within(main()).getByRole('combobox', { name: OWN_WORDS.coverageSample })
    await userEvent.selectOptions(organism, 'barcode02')
    await waitFor(() => expect(region().getAttribute('data-coverage-key')).toBe('barcode02|1639|minimap2'))
    expect(region().querySelector('[data-skeleton]')).not.toBeNull()
    expect(region().querySelectorAll('[data-cov-plot]')).toHaveLength(0)
  })

  it("the stretch note and the table notes are Python's, verbatim", async () => {
    const cumulative = wholeGenome.detail.cumulative!
    const long = Array.from({ length: 500 }, (_, i) => i)
    const body = withDetail({
      depth: depthSeries({ below_note: 'SENTINEL 250 stretches; the 50 longest are marked' }),
      cumulative: { ...cumulative, x: long, y: long.map((i) => 100 - i / 5), listed: false, table_note: 'SENTINEL cumulative table note' },
    })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    expect(within(plot('depth')).getByText('SENTINEL 250 stretches; the 50 longest are marked')).toBeVisible()
    expect(within(plot('depth')).getByText('SENTINEL depth table note')).toBeInTheDocument()
    // A curve Python does not list has no point rows; its note says why.
    expect(plot('cumulative').querySelectorAll('tbody tr')).toHaveLength(0)
    expect(within(plot('cumulative')).getByText('SENTINEL cumulative table note')).toBeInTheDocument()
  })

  it('the detail stays within its element budget at the bounds Python sets', async () => {
    // The largest detail Python sends: 5,000 depth points with 50 marked
    // stretches and their note, a cumulative curve of 500 points (not
    // listed), 50 histogram bins, five statistics, the caveat.
    const x = Array.from({ length: 5000 }, (_, i) => i * 1000)
    const below = Array.from({ length: 50 }, (_, i) => ({ start: i * 100_000, end: i * 100_000 + 2000 }))
    const long = Array.from({ length: 500 }, (_, i) => i)
    const body = withDetail({
      depth: depthSeries({ x, y: x.map((_v, i) => (i % 2 ? 20 : 5)), below, below_note: 'SENTINEL note' }),
      cumulative: { ...wholeGenome.detail.cumulative!, x: long, y: long.map((i) => 100 - i / 5), listed: false, table_note: 'n' },
      caveat: 'SENTINEL caveat',
    })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ [DETAIL]: () => Response.json(body) }) })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    expect(plot('depth').querySelectorAll('rect[data-marked]')).toHaveLength(50)
    const elements = region().querySelectorAll('*').length
    console.info(`coverage detail elements at the bounds: ${elements}`)
    expect(elements).toBeLessThan(800)
  })

  it('results.changed refetches the open coverage detail', async () => {
    const later = withDetail({ interpretation_text: 'SENTINEL after the PAF grew' })
    let calls = 0
    await renderApp({
      url: '/validation?tab=coverage',
      answers: answers({ [DETAIL]: () => Response.json(calls++ === 0 ? wholeGenome : later) }),
    })
    await waitFor(() => expect(plot('depth')).not.toBeNull())
    expect(count(`/api/v1${DETAIL}`)).toBe(1)
    await emit('results.changed')
    expect(await within(main()).findByText('SENTINEL after the PAF grew')).toBeInTheDocument()
    expect(count(`/api/v1${DETAIL}`)).toBe(2)
    await emit('config.changed')
    expect(count(`/api/v1${DETAIL}`)).toBe(3)
    // A run status does not move the PAF: the detail is not read again for it.
    await emit('run.status')
    expect(count(`/api/v1${DETAIL}`)).toBe(3)
  })
})
