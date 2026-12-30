import { act, waitFor, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationCoverageResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

type Section = ValidationCoverageResponse['section']
type Card = Section['cards'][number]

const blast = fixture('validation', 'populated')
const populated = fixture('validation_coverage', 'populated')

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    '/validation': () => Response.json(blast),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length
const pending = () => new Promise<Response>(() => {})
const cards = () => within(main()).queryAllByRole('article').map((a) => a.getAttribute('data-key'))
const search = (router: { state: { location: { search: unknown } } }) => router.state.location.search as Record<string, unknown>

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

/** A copy of `body` whose section has these fields. */
function withSection(body: ValidationCoverageResponse, fields: Partial<Section>): ValidationCoverageResponse {
  return { ...body, section: { ...body.section, ...fields } }
}

/** A card like the populated fixture's first, with these fields. */
function card(fields: Partial<Card>): Card {
  const base = populated.section.cards[0]
  const key = fields.key ?? `${fields.sample_id ?? base.sample_id}|${fields.taxid ?? base.taxid}|minimap2`
  return { ...base, ...fields, key }
}

/** The style attribute of `el` and of every element inside it. */
function styles(el: HTMLElement): string {
  return [el, ...el.querySelectorAll<HTMLElement>('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('Genome Coverage tab', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('the Genome Coverage tab shows the summary, the checks line and the reads line verbatim', async () => {
    const body = withSection(populated, {
      summary: { ...populated.section.summary, checks_text: 'SENTINEL checks line', reads_text: 'SENTINEL reads line',
        failed: 1, failed_text: 'SENTINEL failed line' },
    })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(body) }) })
    const summary = await within(main()).findByRole('region', { name: WORDS.summaryTitle })
    const s = body.section.summary
    const counts = [...summary.querySelectorAll('[data-count]')].map((el) => [el.getAttribute('data-count'), el.textContent])
    expect(counts).toEqual([
      ['confirmed', `${s.confirmed}${WORDS.confirmed}`], ['partial', `${s.partial}${WORDS.partial}`],
      ['low', `${s.low}${WORDS.low}`], ['no_data', `${s.no_data}${WORDS.noData}`],
    ])
    expect(within(summary).getByText('SENTINEL checks line')).toBeInTheDocument()
    expect(within(summary).getByText('SENTINEL reads line')).toBeInTheDocument()
    expect(within(summary).getByText('SENTINEL failed line')).toBeInTheDocument()
    expect(styles(summary)).not.toMatch(/tone-(ok|danger)/)
    // The coverage cards, not the BLAST cards, and the parts in the order of the current interface.
    expect(cards()).toEqual(body.section.cards.map((c) => c.key))
    const order = [...main().querySelectorAll('[data-val-part]')].map((el) => el.getAttribute('data-val-part'))
    expect(order).toEqual(['heading', 'banner', 'view', 'subtabs', 'coverage-summary', 'coverage-controls',
      'coverage-detail', 'coverage-cards', 'help'])
    // The banner states the coverage response's scope and criteria lines.
    expect(within(main()).getByText(body.scope_text)).toBeInTheDocument()
    expect(within(main()).getByText(body.criteria_text)).toBeInTheDocument()
    expect(within(main()).queryByRole('combobox', { name: WORDS.filterBy })).toBeNull()
  })

  it("Coverage Not Run and No Coverage Confirmed show Python's sentences", async () => {
    for (const name of ['not_run', 'none_confirmed', 'sample_without_results']) {
      const base = fixture('validation_coverage', name)
      const body = withSection(base, { coverage_title: `SENTINEL title ${name}`, coverage_message: `SENTINEL message ${name}` })
      const path = base.sample === 'All Samples' ? '/validation/coverage' : `/samples/${base.sample}/validation/coverage`
      const url = base.sample === 'All Samples' ? '/validation?tab=coverage' : `/validation?tab=coverage&sample=${base.sample}`
      const blastPath = base.sample === 'All Samples' ? '/validation' : `/samples/${base.sample}/validation`
      const { unmount } = await renderApp({
        url, answers: answers({ [path]: () => Response.json(body), [blastPath]: () => Response.json(blast) }),
      })
      const title = await within(main()).findByText(`SENTINEL title ${name}`)
      const box = title.closest('[data-coverage-state]') as HTMLElement
      expect(box.getAttribute('data-coverage-state'), name).toBe(base.section.coverage_state)
      expect(box, name).toHaveTextContent(`SENTINEL message ${name}`)
      expect(box.querySelector('svg'), name).not.toBeNull()
      expect(styles(box), name).not.toMatch(/tone-(ok|danger)/)
      expect(within(main()).queryByRole('region', { name: WORDS.summaryTitle }), name).toBeNull()
      expect(within(main()).queryByRole('button', { name: OWN_WORDS.apply }), name).toBeNull()
      expect(within(main()).queryAllByRole('article'), name).toHaveLength(0)
      unmount()
    }
    // A view that is not ok leads with its own state: the diagnosis, or the
    // failed read, never the coverage state's title (which under method blast
    // reads Coverage Not Run).
    const disabled = fixture('validation_coverage', 'disabled')
    let view = await renderApp({
      url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(disabled) }),
    })
    const diagnosis = disabled.section.diagnosis!
    const notice = await within(main()).findByText(diagnosis.title)
    expect(notice.closest('[data-diagnosis]')).toHaveTextContent(diagnosis.headline)
    view.unmount()
    const error = withSection(fixture('validation_coverage', 'error'), {
      coverage_state: 'not_run', coverage_title: 'SENTINEL not run title', coverage_message: 'SENTINEL not run message',
    })
    view = await renderApp({
      url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(error) }),
    })
    const alert = await within(main()).findByRole('alert')
    expect(alert).toHaveTextContent(error.section.message)
    expect(within(main()).queryByText('SENTINEL not run title')).toBeNull()
  })

  it('a coverage card shows Mapping Confidence and the genome breadth', async () => {
    const shown = card({
      key: 'barcode01|4005020|both', taxid: 4005020, method: 'both', metric_label: 'SENTINEL metric label',
      metric_text: 'SENTINEL 41 / 60', metric_hint: 'SENTINEL hint', genome_breadth_text: 'SENTINEL 12.5%',
      genome_breadth_label: 'SENTINEL breadth label',
    })
    const body = withSection(populated, { cards: [shown] })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(body) }) })
    const article = await within(main()).findByRole('article')
    expect(article.getAttribute('data-key')).toBe(shown.key)
    for (const text of [shown.species, shown.badge, shown.explanation, shown.reads_text, shown.identity_text,
      'SENTINEL metric label', 'SENTINEL 41 / 60', 'SENTINEL hint', 'SENTINEL breadth label', 'SENTINEL 12.5%',
      shown.detail_text, WORDS.sampleLine(shown.sample_id)]) {
      expect(article.textContent, text).toContain(text)
    }
    // V14: a both result in this tab shows the coverage metrics, not BLAST's.
    expect(article.textContent).not.toContain(WORDS.readAlignment)
    expect(within(article).getByRole('button', { name: new RegExp(`^${WORDS.viewCoverage}`) })).toBeInTheDocument()
  })

  it('the cards show at most 30 until Show all', async () => {
    const many = Array.from({ length: 34 }, (_, i) => card({ taxid: 1000 + i, species: `Species ${i}` }))
    const body = withSection(populated, { cards: many })
    await renderApp({ url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(body) }) })
    await within(main()).findAllByRole('article')
    // In the server's order (V15), the first 30.
    expect(cards()).toEqual(many.slice(0, 30).map((c) => c.key))
    expect(within(main()).getByText(WORDS.showing(30, 34))).toBeInTheDocument()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.showAll(34) }))
    expect(cards()).toHaveLength(34)
    expect(within(main()).getByText(WORDS.showingAll(34))).toBeInTheDocument()
  })

  it('View Coverage on a card selects its result and scrolls to the plots', async () => {
    const scroll = vi.fn()
    Element.prototype.scrollIntoView = scroll
    const { router } = await renderApp({
      url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(populated) }),
    })
    await within(main()).findAllByRole('article')
    const target = populated.section.cards[3]
    const article = main().querySelector(`article[data-key="${CSS.escape(target.key)}"]`) as HTMLElement
    await userEvent.click(within(article).getByRole('button', { name: new RegExp(`^${WORDS.viewCoverage}`) }))
    await waitFor(() => expect(search(router).coverage).toBe(target.key))
    const organism = within(main()).getByRole('combobox', { name: OWN_WORDS.coverageOrganism })
    expect(organism).toHaveValue(target.key)
    const detail = main().querySelector('[data-val-part="coverage-detail"]') as HTMLElement
    expect(detail.getAttribute('data-coverage-key')).toBe(target.key)
    expect(scroll).toHaveBeenCalled()
    expect(scroll.mock.contexts.at(-1)).toBe(detail)
    expect(document.activeElement).toBe(detail)
  })

  // Seven rounds of typed input: 1 to 4 s on the development machine at a
  // load of 3.5, the one test to pass the default 5 s under load (F-1).
  it('the MAPQ filter and the depth threshold refuse values outside their ranges and say why', { timeout: 20_000 }, async () => {
    const { router } = await renderApp({
      url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(populated) }),
    })
    const mapq = await within(main()).findByRole('spinbutton', { name: WORDS.mapqLabel })
    const depth = within(main()).getByRole('spinbutton', { name: WORDS.depthLabel })
    expect(mapq).toHaveValue(0)
    expect(depth).toHaveValue(10)
    const apply = within(main()).getByRole('button', { name: OWN_WORDS.apply })
    for (const [field, text, why] of [
      [mapq, '61', OWN_WORDS.mapqRange], [mapq, '-1', OWN_WORDS.mapqRange], [mapq, '2.5', OWN_WORDS.mapqRange],
      [mapq, '', OWN_WORDS.mapqRange], [depth, '0', OWN_WORDS.depthRange], [depth, '1001', OWN_WORDS.depthRange],
    ] as const) {
      await userEvent.clear(mapq)
      await userEvent.type(mapq, '0')
      await userEvent.clear(depth)
      await userEvent.type(depth, '10')
      await userEvent.clear(field)
      if (text !== '') await userEvent.type(field, text)
      await userEvent.click(apply)
      expect(field, text).toHaveAttribute('aria-invalid', 'true')
      expect(field, text).toHaveAccessibleDescription(expect.stringContaining(why))
      expect(within(main()).getByText(why)).toBeInTheDocument()
      expect(search(router).min_mapq, text).toBeUndefined()
      expect(search(router).depth, text).toBeUndefined()
    }
    // The bounds themselves are accepted.
    await userEvent.clear(mapq)
    await userEvent.type(mapq, '60')
    await userEvent.clear(depth)
    await userEvent.type(depth, '1000')
    await userEvent.click(apply)
    await waitFor(() => expect(search(router).min_mapq).toBe('60'))
    expect(search(router).depth).toBe('1000')
    expect(mapq).not.toHaveAttribute('aria-invalid', 'true')
    expect(within(main()).queryByText(OWN_WORDS.mapqRange)).toBeNull()
  })

  it('Apply writes min_mapq and depth to the URL', async () => {
    const { router } = await renderApp({
      url: '/validation?tab=coverage&sample=barcode05',
      answers: answers({
        '/samples/barcode05/validation': () => Response.json(fixture('validation', 'one_sample')),
        '/samples/barcode05/validation/coverage': () => Response.json(populated),
      }),
    })
    const mapq = await within(main()).findByRole('spinbutton', { name: WORDS.mapqLabel })
    const depth = within(main()).getByRole('spinbutton', { name: WORDS.depthLabel })
    await userEvent.clear(mapq)
    await userEvent.type(mapq, '20')
    await userEvent.clear(depth)
    await userEvent.type(depth, '5')
    // Nothing is written before Apply.
    expect(search(router).min_mapq).toBeUndefined()
    await userEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.apply }))
    await waitFor(() => expect(search(router).min_mapq).toBe('20'))
    expect(search(router)).toMatchObject({ tab: 'coverage', sample: 'barcode05', depth: '5' })
    // The applied values are what the controls show.
    expect(mapq).toHaveValue(20)
    expect(depth).toHaveValue(5)
    // A URL's values are the controls' starting values.
    await act(async () => {
      await router.navigate({ to: '/validation', search: { tab: 'coverage', sample: 'barcode05', min_mapq: '30', depth: '25' } })
    })
    expect(within(main()).getByRole('spinbutton', { name: WORDS.mapqLabel })).toHaveValue(30)
    expect(within(main()).getByRole('spinbutton', { name: WORDS.depthLabel })).toHaveValue(25)
  })

  it("the selector lists coverage results grouped by sample with Python's labels", async () => {
    const body = withSection(populated, {
      selector: populated.section.selector.map((g) => ({ ...g, label: `SENTINEL ${g.label}` })),
      entries: populated.section.entries.map((e) => ({ ...e, label: `SENTINEL ${e.label}` })),
    })
    const { router } = await renderApp({
      url: '/validation?tab=coverage', answers: answers({ '/validation/coverage': () => Response.json(body) }),
    })
    const sampleSelect = await within(main()).findByRole('combobox', { name: OWN_WORDS.coverageSample })
    const organism = within(main()).getByRole('combobox', { name: OWN_WORDS.coverageOrganism })
    expect(within(main()).getByRole('group', { name: WORDS.coverageChoice })).toBeInTheDocument()
    const labels = (el: HTMLElement) => [...el.querySelectorAll('option:not([disabled])')].map((o) => o.textContent)
    expect(labels(sampleSelect)).toEqual(body.section.selector.map((g) => g.label))
    // The first entry is chosen by default, and its sample.
    const first = body.section.entries[0]
    expect(organism).toHaveValue(first.key)
    expect(sampleSelect).toHaveValue(first.sample)
    expect(labels(organism)).toEqual(body.section.entries.filter((e) => e.sample === first.sample).map((e) => e.label))
    expect(main().querySelector('[data-val-part="coverage-detail"]')?.getAttribute('data-coverage-key')).toBe(first.key)
    // Choosing a sample chooses its first entry, in Python's order.
    await userEvent.selectOptions(sampleSelect, 'barcode05')
    const fives = body.section.entries.filter((e) => e.sample === 'barcode05')
    await waitFor(() => expect(search(router).coverage).toBe(fives[0].key))
    expect(labels(organism)).toEqual(fives.map((e) => e.label))
    await userEvent.selectOptions(organism, fives[1].key)
    await waitFor(() => expect(search(router).coverage).toBe(fives[1].key))
    // A chosen result that has left the view is stated; nothing is shown in its place.
    await act(async () => {
      await router.navigate({ to: '/validation', search: { tab: 'coverage', coverage: 'barcode09|1|minimap2' } })
    })
    expect(within(main()).getByText(OWN_WORDS.resultGone)).toBeInTheDocument()
    expect(main().querySelector('[data-val-part="coverage-detail"]')).toBeNull()
  })

  it('the coverage export link names the sample and the view', async () => {
    const { unmount } = await renderApp({
      url: '/validation?tab=coverage&sample=bar%20code%2F1',
      answers: answers({
        '/samples/bar%20code%2F1/validation': () => Response.json(fixture('validation', 'one_sample')),
        '/samples/bar%20code%2F1/validation/coverage': () => Response.json(fixture('validation_coverage', 'one_sample')),
      }),
    })
    const link = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(link.getAttribute('href')).toBe('/api/v1/samples/bar%20code%2F1/validation/coverage/export')
    expect(link).toHaveAttribute('download')
    unmount()
    // The single-batch view exports the batch shown, as the server applied it.
    await renderApp({
      url: '/validation?tab=coverage&view=batch',
      answers: answers({
        '/validation?view=batch': () => Response.json(fixture('validation', 'batch')),
        '/validation/coverage?view=batch': () => Response.json(fixture('validation_coverage', 'batch')),
      }),
    })
    const batchLink = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(batchLink.getAttribute('href')).toBe('/api/v1/validation/coverage/export?view=batch&batch=1')
  })

  it('a new sample starts from loading; the tab keeps its controls within one sample', async () => {
    const one = fixture('validation_coverage', 'one_sample')
    const { router } = await renderApp({
      url: '/validation?tab=coverage&sample=barcode01',
      answers: answers({
        '/samples/barcode01/validation': () => Response.json(fixture('validation', 'one_sample')),
        '/samples/barcode01/validation/coverage': () => Response.json(one),
        '/samples/barcode01/validation?view=batch': pending,
        '/samples/barcode01/validation/coverage?view=batch': pending,
        '/samples/barcode02/validation': pending,
        '/samples/barcode02/validation/coverage': pending,
      }),
    })
    await within(main()).findAllByRole('article')
    // Another view of the same sample keeps the cards and the controls, with
    // the draft value, under the Updating mark.
    const mapq = within(main()).getByRole('spinbutton', { name: WORDS.mapqLabel })
    await userEvent.clear(mapq)
    await userEvent.type(mapq, '7')
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewBatch }))
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    expect(cards()).toEqual(one.section.cards.map((c) => c.key))
    expect(within(main()).getByRole('spinbutton', { name: WORDS.mapqLabel })).toBe(mapq)
    expect(mapq).toHaveValue(7)
    expect(within(main()).queryByRole('link', { name: WORDS.exportReport })).toBeNull()
    expect(within(main()).getByRole('button', { name: WORDS.exportReport })).toHaveAttribute('aria-disabled', 'true')
    // A new sample starts from loading, never from another sample's results.
    await act(async () => {
      await router.navigate({ to: '/validation', search: { tab: 'coverage', sample: 'barcode02' } })
    })
    expect(main().querySelector('[data-skeleton]')).not.toBeNull()
    expect(within(main()).queryAllByRole('article')).toHaveLength(0)
    expect(within(main()).queryByText(one.section.summary.checks_text)).toBeNull()
    expect(within(main()).queryByRole('spinbutton', { name: WORDS.mapqLabel })).toBeNull()
  })

  it("a new sample drops the previous sample's chosen results, so its own default applies", async () => {
    const one = fixture('validation_coverage', 'one_sample')
    const chosen = one.section.cards[0].key
    const other = withSection(one, {
      cards: [card({ key: 'barcode02|1639|minimap2', sample_id: 'barcode02', taxid: 1639, species: 'Listeria monocytogenes' })],
      entries: [{ key: 'barcode02|1639|minimap2', sample: 'barcode02', label: 'Listeria monocytogenes (taxid 1639)' }],
      selector: [{ sample: 'barcode02', count: 1, header: '-- barcode02 (1 species) --', label: 'barcode02 (1 species)' }],
    })
    const { router } = await renderApp({
      url: `/validation?tab=coverage&sample=barcode01&coverage=${encodeURIComponent(chosen)}&consensus=barcode01%7C1773&read=${encodeURIComponent('barcode01|1773|blast')}`,
      answers: answers({
        '/samples/barcode01/validation/coverage': () => Response.json(one),
        '/samples/barcode02/validation/coverage': () => Response.json(other),
      }),
    })
    await within(main()).findAllByRole('article')
    expect(main().querySelector('[data-val-part="coverage-detail"]')?.getAttribute('data-coverage-key')).toBe(chosen)
    // The sample selector keeps the rest of the URL, as useSelectedSample does.
    await act(async () => {
      await router.navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, sample: 'barcode02' }) } as never)
    })
    await waitFor(() => expect(search(router).coverage).toBeUndefined())
    expect(search(router)).toMatchObject({ tab: 'coverage', sample: 'barcode02' })
    expect(search(router).consensus).toBeUndefined()
    expect(search(router).read).toBeUndefined()
    await within(main()).findAllByRole('article')
    expect(main().querySelector('[data-coverage-gone]')).toBeNull()
    expect(main().querySelector('[data-val-part="coverage-detail"]')?.getAttribute('data-coverage-key'))
      .toBe('barcode02|1639|minimap2')
  })

  it('a link to the open result with its sample keeps the result', async () => {
    const one = fixture('validation_coverage', 'one_sample')
    const key = one.section.cards.at(-1)!.key
    const { router } = await renderApp({
      url: `/validation?tab=coverage&coverage=${encodeURIComponent(key)}`,
      answers: answers({
        '/validation/coverage': () => Response.json(populated),
        '/samples/barcode01/validation/coverage': () => Response.json(one),
      }),
    })
    await within(main()).findAllByRole('article')
    await act(async () => {
      await router.navigate({ to: '/validation', search: { tab: 'coverage', sample: 'barcode01', coverage: key }, state: { result: 'job-1' } } as never)
    })
    await within(main()).findAllByRole('article')
    expect(search(router)).toMatchObject({ sample: 'barcode01', coverage: key })
    expect(main().querySelector('[data-val-part="coverage-detail"]')?.getAttribute('data-coverage-key')).toBe(key)
  })

  it('the coverage tab reads only its own route: the banner and the view controls come from it', async () => {
    const body: ValidationCoverageResponse = {
      ...populated, scope_text: 'SENTINEL scope line', criteria_text: 'SENTINEL criteria line',
      batch: { ...populated.batch, options: [{ label: 'SENTINEL Batch 9', value: '9' }] },
    }
    const a = answers({ '/validation/coverage': () => Response.json(body) })
    a['/validation?view=batch'] = pending
    a['/validation/coverage?view=batch'] = pending
    await renderApp({ url: '/validation?tab=coverage', answers: a })
    const banner = await within(main()).findByRole('region', { name: WORDS.bannerTitle })
    await waitFor(() => expect(banner).toHaveTextContent('SENTINEL scope line'))
    expect(banner).toHaveTextContent('SENTINEL criteria line')
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewBatch }))
    expect(within(main()).getByRole('option', { name: 'SENTINEL Batch 9' })).toBeInTheDocument()
    for (const type of ['results.changed', 'config.changed', 'samples.changed', 'run.status']) await emit(type)
    expect(vi.mocked(fetch).mock.calls.map((c) => String(c[0])).filter((u) => /\/api\/v1\/validation(\?|$)/.test(u))).toEqual([])
  })

  it("a coverage view whose request failed keeps the last answer's banner and view controls", async () => {
    const a = answers({ '/validation/coverage': () => Response.json(populated) })
    a['/validation/coverage?view=batch'] = () => Response.json({ detail: 'boom' }, { status: 500 })
    await renderApp({ url: '/validation?tab=coverage', answers: a })
    await within(main()).findAllByRole('article')
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewBatch }))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(await within(main()).findByText(OWN_WORDS.coverageError)).toBeInTheDocument()
    expect(within(main()).getByRole('region', { name: WORDS.bannerTitle })).toHaveTextContent(populated.scope_text)
    expect(within(main()).getByRole('radio', { name: WORDS.viewCumulative })).toBeInTheDocument()
  })

  it('results.changed, config.changed, samples.changed and run.status refetch the section', async () => {
    const later = withSection(populated, {
      summary: { ...populated.section.summary, checks_text: 'Checks: 5 (sample and organism pairs); species: 4' },
    })
    let calls = 0
    await renderApp({
      url: '/validation?tab=coverage',
      answers: answers({ '/validation/coverage': () => Response.json(calls++ === 0 ? populated : later) }),
    })
    const summary = await within(main()).findByRole('region', { name: WORDS.summaryTitle })
    expect(within(summary).getByText(populated.section.summary.checks_text)).toBeInTheDocument()
    expect(count('/api/v1/validation/coverage')).toBe(1)
    await emit('results.changed')
    await waitFor(() => expect(within(main()).getByText(later.section.summary.checks_text)).toBeInTheDocument())
    expect(count('/api/v1/validation/coverage')).toBe(2)
    await emit('config.changed')
    expect(count('/api/v1/validation/coverage')).toBe(3)
    await emit('samples.changed')
    expect(count('/api/v1/validation/coverage')).toBe(4)
    await emit('run.status')
    expect(count('/api/v1/validation/coverage')).toBe(5)
    // An event that does not concern the page does not refetch it.
    await emit('verdict.changed')
    expect(count('/api/v1/validation/coverage')).toBe(5)
  })
})
