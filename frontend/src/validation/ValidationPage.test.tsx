import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

type Row = ValidationResponse['view']['rows'][number]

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

const populated = fixture('validation', 'populated')
const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length
const pending = () => new Promise<Response>(() => {})
const cards = () => within(main()).queryAllByRole('article').map((a) => a.getAttribute('data-key'))

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

/** A copy of `body` whose view holds these rows (and the summary unchanged). */
function withRows(body: ValidationResponse, rows: Row[]): ValidationResponse {
  return { ...body, view: { ...body.view, rows } }
}

/** A row like the populated fixture's first, with these fields. */
function row(fields: Partial<Row>): Row {
  const base = populated.view.rows[0]
  const key = fields.key ?? `${fields.sample_id ?? base.sample_id}|${fields.taxid ?? base.taxid}|blast`
  return { ...base, ...fields, key }
}

/** The style attribute of `el` and of every element inside it. */
function styles(el: HTMLElement): string {
  return [el, ...el.querySelectorAll<HTMLElement>('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('ValidationPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it("shows the heading, the introduction, the banner and the help card in Dash's words, and the scope and criteria lines the API sends", async () => {
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(populated) }) })
    expect(await within(main()).findByText(populated.view.scope_text)).toBeInTheDocument()
    expect(within(main()).getByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    expect(within(main()).getByRole('heading', { level: 2, name: WORDS.heading })).toBeInTheDocument()
    expect(within(main()).getByText(WORDS.intro)).toBeInTheDocument()
    const banner = within(main()).getByRole('region', { name: WORDS.bannerTitle })
    const text = banner.textContent ?? ''
    for (const words of [WORDS.scopeLabel, WORDS.scopeBefore, WORDS.scopeTab, WORDS.scopeGenome, WORDS.scopeSameTab,
      WORDS.scopeAfter, WORDS.sampleFilterLabel, WORDS.sampleFilter, WORDS.criteriaLabel]) {
      expect(text).toContain(words)
    }
    expect(text).toContain(populated.view.scope_text)
    expect(text).toContain(populated.view.criteria_text)
    const help = within(main()).getByRole('region', { name: WORDS.helpTitle })
    for (const words of [WORDS.helpStatusHeading, WORDS.helpConfirmed, WORDS.helpPartial, WORDS.helpLow, WORDS.helpNoData,
      WORDS.helpTodoHeading, WORDS.todoConfirmed, WORDS.todoPartial, WORDS.todoLow, WORDS.todoNoData, WORDS.important]) {
      expect(help.textContent).toContain(words)
    }
    expect(help.textContent).not.toMatch(/\b(green|amber|red)\b/i)
    // The parts in the order of the current interface.
    const order = [...main().querySelectorAll('[data-val-part]')].map((el) => el.getAttribute('data-val-part'))
    expect(order).toEqual(['heading', 'banner', 'view', 'subtabs', 'summary', 'cards', 'chart', 'table', 'reads', 'help'])
  })

  it('each diagnosis shows its title, headline and detail, never red', async () => {
    const tones = { secondary: 'neutral', info: 'info', warning: 'caution' } as const
    for (const name of ['waiting', 'disabled', 'missing_databases', 'running_realtime', 'no_folder', 'no_species']) {
      const body = fixture('validation', name)
      const diagnosis = body.view.diagnosis!
      const { unmount } = await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(body) }) })
      const notice = await within(main()).findByText(diagnosis.title)
      const box = notice.closest('[data-diagnosis]') as HTMLElement
      expect(box.getAttribute('data-diagnosis'), name).toBe(diagnosis.code)
      expect(box.textContent, name).toContain(diagnosis.headline)
      expect(box.textContent, name).toContain(diagnosis.detail)
      expect(box.getAttribute('data-tone'), name).toBe(tones[diagnosis.severity])
      expect(styles(box), name).not.toMatch(/tone-(ok|danger)/)
      expect(box.querySelector('svg'), name).not.toBeNull()
      // No summary, no cards: there is nothing to count.
      expect(within(main()).queryByRole('region', { name: WORDS.summaryTitle }), name).toBeNull()
      expect(within(main()).queryAllByRole('article'), name).toHaveLength(0)
      unmount()
    }
    // A failed read is the view's error message, a caution and an alert.
    const error = fixture('validation', 'error')
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(error) }) })
    const alert = await within(main()).findByRole('alert')
    expect(alert).toHaveTextContent(error.view.message)
    expect(alert.closest('[data-tone]')?.getAttribute('data-tone')).toBe('caution')
  })

  it("BLAST Not Run and No BLAST Results show the API's sentences", async () => {
    const notRun = fixture('validation', 'blast_not_run')
    const none: ValidationResponse = {
      ...notRun,
      view: {
        ...notRun.view, blast_state: 'none', blast_title: 'No BLAST Results',
        blast_message: 'No BLAST read validation results found for the current sample.',
      },
    }
    for (const body of [notRun, none]) {
      const { unmount } = await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(body) }) })
      const title = await within(main()).findByText(body.view.blast_title!)
      const box = title.closest('[data-blast-state]') as HTMLElement
      expect(box.getAttribute('data-blast-state')).toBe(body.view.blast_state)
      expect(box).toHaveTextContent(body.view.blast_message!)
      // The information icon: the shield with a check is the Confirmed icon on this page.
      expect(box.querySelector('svg.tabler-icon-info-circle')).not.toBeNull()
      expect(box.querySelector('svg.tabler-icon-shield-check')).toBeNull()
      expect(within(main()).queryByRole('region', { name: WORDS.summaryTitle })).toBeNull()
      expect(within(main()).queryByRole('combobox', { name: WORDS.filterBy })).toBeNull()
      unmount()
    }
  })

  it('a sample without results states the sample', async () => {
    const body = fixture('validation', 'sample_without_results')
    await renderApp({
      url: '/validation?sample=barcode04',
      answers: answers({ '/samples/barcode04/validation': () => Response.json(body) }),
    })
    expect(await within(main()).findByText(body.view.blast_message!)).toBeInTheDocument()
    expect(body.view.blast_message).toContain('barcode04')
    expect(within(main()).getByText(body.view.blast_title!)).toBeInTheDocument()
    expect(within(main()).getByText(body.view.scope_text)).toBeInTheDocument()
    expect(main().textContent).not.toContain('Waiting for validation results from the pipeline.')
  })

  it('the summary shows the counts, the checks and species line, the reads line and the failure line verbatim', async () => {
    for (const body of [populated, fixture('validation', 'failed')]) {
      const { unmount } = await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(body) }) })
      const summary = await within(main()).findByRole('region', { name: WORDS.summaryTitle })
      const s = body.view.blast
      const counts = [...summary.querySelectorAll('[data-count]')].map((el) => [el.getAttribute('data-count'), el.textContent])
      expect(counts).toEqual([
        ['confirmed', `${s.confirmed}${WORDS.confirmed}`], ['partial', `${s.partial}${WORDS.partial}`],
        ['low', `${s.low}${WORDS.low}`], ['no_data', `${s.no_data}${WORDS.noData}`],
      ])
      expect(within(summary).getByText(s.checks_text)).toBeInTheDocument()
      expect(within(summary).getByText(s.reads_text)).toBeInTheDocument()
      if (s.failed_text === null) expect(summary.querySelector('[data-failed]')).toBeNull()
      else expect(within(summary).getByText(s.failed_text)).toBeInTheDocument()
      expect(styles(summary)).not.toMatch(/tone-(ok|danger)/)
      unmount()
    }
  })

  it('the cards show at most 30 until Show all', async () => {
    const rows = Array.from({ length: 34 }, (_, i) => row({ taxid: 1000 + i, species: `Species ${i}`, percent_validated: 99 - i }))
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(withRows(populated, rows)) }) })
    await within(main()).findAllByRole('article')
    expect(cards()).toHaveLength(30)
    expect(within(main()).getByText(WORDS.showing(30, 34))).toBeInTheDocument()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.showAll(34) }))
    expect(cards()).toHaveLength(34)
    expect(within(main()).getByText(WORDS.showingAll(34))).toBeInTheDocument()
    expect(within(main()).queryByRole('button', { name: WORDS.showAll(34) })).toBeNull()
    // A change of sort starts from the cap again.
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.sortBy }), 'validated_reads')
    expect(cards()).toHaveLength(30)
  })

  it('the card filter offers the status words and Failed', async () => {
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(populated) }) })
    const filter = await within(main()).findByRole('combobox', { name: WORDS.filterBy })
    const options = within(filter).getAllByRole('option')
    expect(options.map((o) => o.textContent)).toEqual(populated.view.status_filters.map((f) => f.label))
    expect(options.map((o) => (o as HTMLOptionElement).value)).toEqual(populated.view.status_filters.map((f) => f.value))
    expect(options.map((o) => o.textContent)).toContain('Failed')
    expect(options.map((o) => o.textContent).join(' ')).not.toMatch(/%/)
    expect(filter).toHaveValue('all')
    const sort = within(main()).getByRole('combobox', { name: WORDS.sortBy })
    expect(within(sort).getAllByRole('option').map((o) => o.textContent)).toEqual(populated.view.sort_options.map((o) => o.label))
    expect(sort).toHaveValue('percent_validated')
  })

  it('the Failed filter shows only failed checks', async () => {
    const body = fixture('validation', 'failed')
    const { router } = await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(body) }) })
    await within(main()).findAllByRole('article')
    expect(cards()).toEqual(body.view.rows.map((r) => r.key))
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.filterBy }), 'failed')
    expect(router.state.location.search).toMatchObject({ status: 'failed' })
    expect(cards()).toEqual(body.view.rows.filter((r) => r.status === 'failed').map((r) => r.key))
    const failed = within(main()).getByRole('article')
    expect(within(failed).getByText('Failed')).toBeInTheDocument()
    // The filter limits the cards only: the summary still counts every check.
    const summary = within(main()).getByRole('region', { name: WORDS.summaryTitle })
    expect(within(summary).getByText(body.view.blast.failed_text!)).toBeInTheDocument()
    // With no match the page says so, naming the filter.
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.filterBy }), 'confirmed')
    expect(cards()).toEqual([])
    expect(within(main()).getByText(WORDS.noMatch('Confirmed'))).toBeInTheDocument()
  })

  it('sorts the cards by status rank then the chosen number, locally', async () => {
    const rows = [
      row({ taxid: 1, species: 'Delta', status: 'low', status_rank: 2, percent_validated: null, validated_reads: 900, identity_mean: 99 }),
      row({ taxid: 2, species: 'Alpha', status: 'confirmed', status_rank: 0, percent_validated: 85, validated_reads: 50, identity_mean: 92 }),
      row({ taxid: 3, species: 'Charlie', status: 'partial', status_rank: 1, percent_validated: 60, validated_reads: 10, identity_mean: null }),
      row({ taxid: 4, species: 'Bravo', status: 'confirmed', status_rank: 0, percent_validated: 95, validated_reads: 20, identity_mean: 97 }),
      row({ taxid: 5, species: 'Echo', status: 'low', status_rank: 2, percent_validated: 20, validated_reads: 5, identity_mean: 91 }),
    ]
    const key = (t: number) => rows.find((r) => r.taxid === t)!.key
    const { router } = await renderApp({
      url: '/validation', answers: answers({ '/validation': () => Response.json(withRows(populated, rows)) }),
    })
    await within(main()).findAllByRole('article')
    const requests = vi.mocked(fetch).mock.calls.length
    expect(cards()).toEqual([4, 2, 3, 5, 1].map(key))
    const sort = within(main()).getByRole('combobox', { name: WORDS.sortBy })
    await userEvent.selectOptions(sort, 'validated_reads')
    expect(router.state.location.search).toMatchObject({ sort: 'validated_reads' })
    expect(cards()).toEqual([2, 4, 3, 1, 5].map(key))
    await userEvent.selectOptions(sort, 'percent_identity_mean')
    expect(cards()).toEqual([4, 2, 3, 1, 5].map(key))
    await userEvent.selectOptions(sort, 'species')
    expect(cards()).toEqual([2, 4, 3, 1, 5].map(key))
    // The default sort leaves the URL.
    await userEvent.selectOptions(sort, 'percent_validated')
    expect(router.state.location.search).not.toHaveProperty('sort')
    expect(vi.mocked(fetch).mock.calls.length).toBe(requests)
  })

  it('an unknown sort or filter in the URL reads as the default', async () => {
    await renderApp({
      url: '/validation?sort=nonsense&status=green',
      answers: answers({ '/validation': () => Response.json(populated) }),
    })
    expect(await within(main()).findByRole('combobox', { name: WORDS.sortBy })).toHaveValue('percent_validated')
    expect(within(main()).getByRole('combobox', { name: WORDS.filterBy })).toHaveValue('all')
    expect(cards()).toHaveLength(populated.view.rows.length)
  })

  it('a confirmed card is not green; a low-confidence card is amber with its word and icon', async () => {
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(populated) }) })
    await within(main()).findAllByRole('article')
    const r0 = populated.view.rows.find((r) => r.status === 'confirmed')!
    const confirmed = main().querySelector<HTMLElement>(`article[data-key="${r0.key}"]`)!
    expect(confirmed.getAttribute('data-status')).toBe('confirmed')
    expect(confirmed.getAttribute('data-tone')).toBe('neutral')
    expect(confirmed.getAttribute('data-strength')).toBe('strong')
    expect(styles(confirmed)).not.toMatch(/tone-(ok|danger)/)
    expect(within(confirmed).getByText(r0.badge)).toBeInTheDocument()
    expect(within(confirmed).getByText(r0.explanation)).toBeInTheDocument()
    expect(within(confirmed).getByText(r0.reads_text)).toBeInTheDocument()
    expect(within(confirmed).getByText(r0.identity_text)).toBeInTheDocument()
    expect(within(confirmed).getByText(r0.read_alignment_text)).toBeInTheDocument()
    expect(within(confirmed).getByText(WORDS.sampleLine(r0.sample_id))).toBeInTheDocument()
    // The detail line is drawn when the API sends one.
    const partial = populated.view.rows.find((r) => r.status === 'partial')!
    expect(partial.detail_text).not.toBe('')
    expect(within(main().querySelector<HTMLElement>(`article[data-key="${partial.key}"]`)!).getByText(partial.detail_text))
      .toBeInTheDocument()
    expect(within(confirmed).getByRole('progressbar', { name: OWN_WORDS.percentValidated }))
      .toHaveAttribute('aria-valuenow', String(r0.percent_validated))
    const low = main().querySelector<HTMLElement>('article[data-status="low"]')!
    expect(low.getAttribute('data-tone')).toBe('caution')
    expect(styles(low)).toMatch(/tone-caution/)
    expect(styles(low)).not.toMatch(/tone-(ok|danger)/)
    const badge = low.querySelector<HTMLElement>('[data-badge]')!
    expect(badge).toHaveTextContent('Low Confidence')
    expect(badge.querySelector('svg')).not.toBeNull()
  })

  it('the batch controls appear only when batches exist, write the URL and show the overflow sentence', async () => {
    const batch = fixture('validation', 'batch')
    const overflow: ValidationResponse = {
      ...batch, view: { ...batch.view, batch: { ...batch.view.batch, overflow_text: '...showing latest 2 of 140 batches' } },
    }
    const { router, unmount } = await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/validation?view=batch': () => Response.json(batch),
        '/validation?view=batch&batch=2': () => Response.json(overflow),
      }),
    })
    const cumulative = await within(main()).findByRole('radio', { name: WORDS.viewCumulative })
    expect(cumulative).toBeChecked()
    expect(within(main()).queryByRole('combobox', { name: OWN_WORDS.batchChoice })).toBeNull()
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewBatch }))
    expect(router.state.location.search).toMatchObject({ view: 'batch' })
    const select = await within(main()).findByRole('combobox', { name: OWN_WORDS.batchChoice })
    await waitFor(() => expect(within(main()).getByRole('radio', { name: WORDS.viewBatch })).toBeChecked())
    await waitFor(() => expect(select).toHaveValue('1'))
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(batch.view.batch.options.map((o) => o.label))
    await userEvent.selectOptions(select, '2')
    expect(router.state.location.search).toMatchObject({ view: 'batch', batch: '2' })
    expect(await within(main()).findByText(overflow.view.batch.overflow_text!)).toBeInTheDocument()
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewCumulative }))
    expect(router.state.location.search).not.toHaveProperty('view')
    expect(router.state.location.search).not.toHaveProperty('batch')
    unmount()
    // No per-batch files: no view choice.
    const failed = fixture('validation', 'failed')
    await renderApp({ url: '/validation', answers: answers({ '/validation': () => Response.json(failed) }) })
    await within(main()).findAllByRole('article')
    expect(within(main()).queryByRole('radio', { name: WORDS.viewCumulative })).toBeNull()
  })

  it('the view controls stay mounted and keep focus while the next view loads', async () => {
    const batch = fixture('validation', 'batch')
    let release: (r: Response) => void = () => {}
    const next = () => new Promise<Response>((resolve) => { release = resolve })
    const { router } = await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/validation?view=batch': next,
        '/validation?view=batch&batch=2': pending,
      }),
    })
    const single = await within(main()).findByRole('radio', { name: WORDS.viewBatch })
    await userEvent.click(single)
    expect(router.state.location.search).toMatchObject({ view: 'batch' })
    // The same control is still there, with focus, and shows the choice; the
    // previous view stays under the Updating mark, banner lines included.
    expect(within(main()).getByRole('radio', { name: WORDS.viewBatch })).toBe(single)
    expect(single).toHaveFocus()
    expect(single).toBeChecked()
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    expect(within(main()).getByText(populated.view.scope_text)).toBeInTheDocument()
    expect(within(main()).getByText(populated.view.criteria_text)).toBeInTheDocument()
    expect(within(main()).getByRole('region', { name: WORDS.summaryTitle })).toBeInTheDocument()
    expect(main().querySelector('[data-skeleton]')).toBeNull()
    await act(async () => {
      release(Response.json(batch))
      await vi.advanceTimersByTimeAsync(0)
    })
    const select = await within(main()).findByRole('combobox', { name: OWN_WORDS.batchChoice })
    expect(within(main()).getByRole('status')).not.toHaveTextContent(OWN_WORDS.updating)
    select.focus()
    await userEvent.selectOptions(select, '2')
    expect(router.state.location.search).toMatchObject({ view: 'batch', batch: '2' })
    expect(within(main()).getByRole('combobox', { name: OWN_WORDS.batchChoice })).toBe(select)
    expect(select).toHaveFocus()
    expect(select).toHaveValue('2')
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    expect(within(main()).getAllByRole('article')).toHaveLength(batch.view.rows.length)
  })

  it('a failing fetch of the next view keeps the view controls with the error, and Cumulative returns', async () => {
    const { router } = await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/validation?view=batch': () => Response.json({ detail: 'boom' }, { status: 500 }),
      }),
    })
    await userEvent.click(await within(main()).findByRole('radio', { name: WORDS.viewBatch }))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(await within(main()).findByText(OWN_WORDS.validationError)).toBeInTheDocument()
    expect(within(main()).getByText(populated.view.scope_text)).toBeInTheDocument()
    const cumulative = within(main()).getByRole('radio', { name: WORDS.viewCumulative })
    await userEvent.click(cumulative)
    expect(router.state.location.search).not.toHaveProperty('view')
    expect(await within(main()).findAllByRole('article')).toHaveLength(populated.view.rows.length)
    expect(within(main()).queryByText(OWN_WORDS.validationError)).toBeNull()
  })

  it('a new sample starts from loading', async () => {
    const one = fixture('validation', 'one_sample')
    const { router } = await renderApp({
      url: '/validation?sample=barcode01',
      answers: answers({
        '/samples/barcode01/validation': () => Response.json(one),
        '/samples/barcode02/validation': pending,
      }),
    })
    await within(main()).findAllByRole('article')
    expect(within(main()).getByText(one.view.scope_text)).toBeInTheDocument()
    await act(async () => {
      await router.navigate({ to: '/validation', search: { sample: 'barcode02' } })
    })
    expect(main().querySelector('[data-skeleton]')).not.toBeNull()
    expect(within(main()).queryAllByRole('article')).toHaveLength(0)
    expect(within(main()).queryByText(one.view.blast.checks_text)).toBeNull()
    // The banner no longer names the previous sample's scope.
    expect(within(main()).queryByText(one.view.scope_text)).toBeNull()
  })

  it('a link to one result keeps its key with the new sample, and shows it in the opened per-read section', async () => {
    const one = fixture('validation', 'one_sample')
    const scroll = vi.fn()
    Element.prototype.scrollIntoView = scroll
    const group = { ...one.view.read_groups[0], sample: 'barcode02', label: 'barcode02' }
    const other = withRows({ ...one, view: { ...one.view, read_groups: [group] } }, [row({ sample_id: 'barcode02', taxid: 1639 })])
    const { router } = await renderApp({
      url: `/validation?sample=barcode01&read=${encodeURIComponent('barcode01|1773|blast')}`,
      answers: answers({
        '/samples/barcode01/validation': () => Response.json(one),
        '/samples/barcode02/validation': () => Response.json(other),
        '/samples/barcode02/validation/1639/reads': () => Response.json(fixture('validation_reads', 'ok')),
      }),
    })
    await within(main()).findAllByRole('article')
    const section = () => within(main()).getByRole('button', { name: WORDS.readsTitle })
    // The parameter alone opens nothing.
    expect(section()).toHaveAttribute('aria-expanded', 'false')
    await act(async () => {
      await router.navigate({
        to: '/validation', search: { sample: 'barcode02', read: 'barcode02|1639|blast' }, state: { result: 'job-1' },
      } as never)
    })
    await waitFor(() => expect(section()).toHaveAttribute('aria-expanded', 'true'))
    expect(router.state.location.search).toMatchObject({ sample: 'barcode02', read: 'barcode02|1639|blast' })
    const asked = () => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]).startsWith('/api/v1/samples/barcode02/validation/1639/reads'))
    await waitFor(() => expect(asked()).toHaveLength(1))
    expect(scroll).toHaveBeenCalledTimes(1)
    // It can be closed again, and stays closed.
    await userEvent.click(section())
    await emit('results.changed')
    expect(section()).toHaveAttribute('aria-expanded', 'false')
    expect(scroll).toHaveBeenCalledTimes(1)
  })

  it('a link to the result that is already open keeps it, whether or not the sample changes with it, and Back restores it', async () => {
    const one = fixture('validation', 'one_sample')
    // Not the sample's first result, which a dropped key would show.
    const key = 'barcode01|1280|blast'
    expect(one.view.rows.findIndex((r) => r.key === key)).toBeGreaterThan(0)
    const { router } = await renderApp({
      url: `/validation?read=${encodeURIComponent(key)}`,
      answers: answers({
        '/validation': () => Response.json(populated),
        '/samples/barcode01/validation': () => Response.json(one),
      }),
    })
    const section = () => within(main()).getByRole('button', { name: WORDS.readsTitle })
    const chosen = () => within(main()).getByLabelText(OWN_WORDS.readsOrganism)
    const follow = (result: string) => act(async () => {
      await router.navigate({ to: '/validation', search: { sample: 'barcode01', read: key }, state: { result } } as never)
    })
    await within(main()).findAllByRole('article')
    await follow('job-1')
    await waitFor(() => expect(section()).toHaveAttribute('aria-expanded', 'true'))
    expect(chosen()).toHaveValue(key)
    expect(router.state.location.search).toMatchObject({ sample: 'barcode01', read: key })
    // Again, with the same address open and the section closed.
    await userEvent.click(section())
    await follow('job-2')
    await waitFor(() => expect(section()).toHaveAttribute('aria-expanded', 'true'))
    expect(chosen()).toHaveValue(key)
    await act(async () => { router.history.go(router.history.length > 2 ? -2 : -1) })
    await waitFor(() => expect(router.state.location.search).not.toHaveProperty('sample'))
    expect(router.state.location.search).toMatchObject({ read: key })
    await waitFor(() => expect(chosen()).toHaveValue(key))
  })

  it('results.changed refetches the summary', async () => {
    const later: ValidationResponse = {
      ...populated, view: { ...populated.view, blast: { ...populated.view.blast, checks_text: 'Checks: 5 (sample and organism pairs); species: 4' } },
    }
    let calls = 0
    await renderApp({
      url: '/validation',
      answers: answers({ '/validation': () => Response.json(calls++ === 0 ? populated : later) }),
    })
    const summary = await within(main()).findByRole('region', { name: WORDS.summaryTitle })
    expect(within(summary).getByText(populated.view.blast.checks_text)).toBeInTheDocument()
    await emit('results.changed')
    await waitFor(() => expect(within(main()).getByText(later.view.blast.checks_text)).toBeInTheDocument())
    expect(count('/api/v1/validation')).toBe(2)
    await emit('config.changed')
    expect(count('/api/v1/validation')).toBe(3)
    await emit('samples.changed')
    expect(count('/api/v1/validation')).toBe(4)
  })

  it('each section renders and requests only when opened', async () => {
    const reads = '/api/v1/samples/barcode01/validation/1773/reads'
    await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/samples/barcode01/validation/1773/reads': () => Response.json(fixture('validation_reads', 'ok')),
      }),
    })
    await within(main()).findByRole('region', { name: WORDS.summaryTitle })
    const titles = [WORDS.matchTitle, WORDS.tableTitle, WORDS.readsTitle]
    // Closed when the page opens, in Dash's order: no chart, no table, no request.
    for (const title of titles) {
      expect(within(main()).getByRole('button', { name: title })).toHaveAttribute('aria-expanded', 'false')
      expect(within(main()).queryByRole('region', { name: title })).toBeNull()
    }
    expect(main().querySelector('[data-bar]')).toBeNull()
    expect(within(main()).queryByRole('table')).toBeNull()
    expect(count(reads)).toBe(0)
    // The chart and the table are drawn from the view already held.
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.matchTitle }))
    const chart = within(main()).getByRole('region', { name: WORDS.matchTitle })
    expect(chart).toHaveTextContent(WORDS.matchIntro)
    expect(chart.querySelectorAll('[data-bar]')).toHaveLength(populated.view.rows.filter((r) => r.identity_mean !== null).length)
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.tableTitle }))
    const table = within(main()).getByRole('region', { name: WORDS.tableTitle })
    expect(table).toHaveTextContent(WORDS.tableIntro)
    expect(within(table).getAllByRole('row')).toHaveLength(populated.view.rows.length + 1)
    expect(count('/api/v1/validation')).toBe(1)
    expect(count(reads)).toBe(0)
    // The per-read detail is requested once it is opened, and once only.
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.readsTitle }))
    expect(within(main()).getByRole('region', { name: WORDS.readsTitle })).toHaveTextContent(WORDS.readsIntro)
    await waitFor(() => expect(count(reads)).toBe(1))
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.readsTitle }))
    expect(within(main()).queryByRole('region', { name: WORDS.readsTitle })).toBeNull()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.readsTitle }))
    expect(count(reads)).toBe(1)
    expect(count('/api/v1/validation')).toBe(1)
  })

  it('results.changed refetches the summary and the open per-read detail', async () => {
    const reads = '/api/v1/samples/barcode01/validation/1773/reads'
    const ok = fixture('validation_reads', 'ok')
    const later = { ...ok, reads: { ...ok.reads, confidence_reasons: ['A later reason.'] } }
    let calls = 0
    await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/samples/barcode01/validation/1773/reads': () => Response.json(calls++ === 0 ? ok : later),
      }),
    })
    await userEvent.click(await within(main()).findByRole('button', { name: WORDS.readsTitle }))
    const region = within(main()).getByRole('region', { name: WORDS.readsTitle })
    expect(await within(region).findByText(ok.reads.confidence_reasons[0])).toBeInTheDocument()
    expect(count('/api/v1/validation')).toBe(1)
    expect(count(reads)).toBe(1)
    await emit('results.changed')
    await waitFor(() => expect(within(region).getByText('A later reason.')).toBeInTheDocument())
    expect(count('/api/v1/validation')).toBe(2)
    expect(count(reads)).toBe(2)
  })

  it('the exports are disabled while the next view loads', async () => {
    await renderApp({
      url: '/validation',
      answers: answers({
        '/validation': () => Response.json(populated),
        '/validation?view=batch': pending,
        '/samples/barcode01/validation/1773/reads': () => Response.json(fixture('validation_reads', 'ok')),
      }),
    })
    await userEvent.click(await within(main()).findByRole('button', { name: WORDS.readsTitle }))
    expect(within(main()).getByRole('link', { name: WORDS.exportReport })).toBeInTheDocument()
    expect(within(main()).getByRole('link', { name: /^Export reads \(TSV\)/ })).toBeInTheDocument()
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewBatch }))
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    expect(within(main()).queryByRole('link', { name: WORDS.exportReport })).toBeNull()
    expect(within(main()).queryByRole('link', { name: /^Export reads/ })).toBeNull()
    const off = within(main()).getByRole('button', { name: WORDS.exportReport })
    expect(off).toHaveAttribute('aria-disabled', 'true')
    expect(off).toHaveAccessibleDescription(OWN_WORDS.exportWhileUpdating)
    expect(within(main()).getByRole('button', { name: /^Export reads \(TSV\)/ })).toHaveAttribute('aria-disabled', 'true')
  })

  it('run.status refetches a diagnosis', async () => {
    await renderApp({
      url: '/validation', answers: answers({ '/validation': () => Response.json(fixture('validation', 'running_realtime')) }),
    })
    await within(main()).findByText('Validation Running')
    expect(count('/api/v1/validation')).toBe(1)
    await emit('run.status')
    expect(count('/api/v1/validation')).toBe(2)
  })

  it('the export link names the sample', async () => {
    const { unmount } = await renderApp({
      url: '/validation?sample=bar%20code%2F1',
      answers: answers({ '/samples/bar%20code%2F1/validation': () => Response.json(fixture('validation', 'one_sample')) }),
    })
    const link = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(link.getAttribute('href')).toBe('/api/v1/samples/bar%20code%2F1/validation/export')
    expect(link).toHaveAttribute('download')
    unmount()
    // The single-batch view exports the batch shown, as the server applied it.
    await renderApp({
      url: '/validation?view=batch',
      answers: answers({ '/validation?view=batch': () => Response.json(fixture('validation', 'batch')) }),
    })
    const batchLink = await within(main()).findByRole('link', { name: WORDS.exportReport })
    expect(batchLink.getAttribute('href')).toBe('/api/v1/validation/export?view=batch&batch=1')
  })

  it('results that are not current stay under the Not current mark and disable the export', async () => {
    const a = answers({ '/validation': () => Response.json(populated) })
    await renderApp({ url: '/validation', answers: a })
    await within(main()).findAllByRole('article')
    expect(within(main()).getByRole('link', { name: WORDS.exportReport })).toBeInTheDocument()
    // A refetch that fails leaves the results on screen, marked not current.
    a['/validation'] = () => Response.json({ detail: 'boom' }, { status: 500 })
    await emit('results.changed')
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000)
    })
    expect(main().querySelector('[data-stale-mark]')).toHaveTextContent(/^Not current, received /)
    expect(within(main()).getAllByRole('article')).toHaveLength(populated.view.rows.length)
    expect(within(main()).getByText(populated.view.blast.checks_text)).toBeInTheDocument()
    expect(within(main()).queryByRole('link', { name: WORDS.exportReport })).toBeNull()
    const off = within(main()).getByRole('button', { name: WORDS.exportReport })
    expect(off).toHaveAttribute('aria-disabled', 'true')
    expect(off.getAttribute('title')).toMatch(/^Not current, received /)
    // When the results are current again, the link returns.
    a['/validation'] = () => Response.json(populated)
    await emit('results.changed')
    expect(await within(main()).findByRole('link', { name: WORDS.exportReport })).toBeInTheDocument()
  })

  it('Genome Coverage and Consensus are tabs that keep the sample and the view', async () => {
    const { router } = await renderApp({
      url: '/validation?sample=barcode01&view=batch',
      answers: answers({
        '/samples/barcode01/validation?view=batch': () => Response.json(fixture('validation', 'batch')),
        '/samples/barcode01/validation/coverage?view=batch': () => Response.json(fixture('validation_coverage', 'batch')),
      }),
    })
    const tabs = await within(main()).findByRole('group', { name: OWN_WORDS.subTabs })
    const currentTab = () => tabs.querySelector('[aria-current="page"]')
    expect(currentTab()).toHaveTextContent(WORDS.tabBlast)
    expect(tabs.querySelectorAll('[aria-current]')).toHaveLength(1)
    const coverageTab = within(tabs).getByRole('link', { name: WORDS.tabCoverage })
    // The tab keeps the sample and the view.
    expect(coverageTab.getAttribute('href')).toBe('/v2/validation?sample=barcode01&view=batch&tab=coverage')
    const consensus = within(tabs).getByRole('link', { name: WORDS.tabConsensus })
    expect(consensus.getAttribute('href')).toBe('/v2/validation?sample=barcode01&view=batch&tab=consensus')
    await userEvent.click(coverageTab)
    await waitFor(() => expect((router.state.location.search as Record<string, unknown>).tab).toBe('coverage'))
    await waitFor(() => expect(currentTab()).toHaveTextContent(WORDS.tabCoverage))
    expect(tabs.querySelectorAll('[aria-current]')).toHaveLength(1)
    expect(within(tabs).getByRole('link', { name: WORDS.tabBlast }).getAttribute('href'))
      .toBe('/v2/validation?sample=barcode01&view=batch')
    // An unknown tab reads as Sequence Matching.
    await act(async () => {
      await router.navigate({ to: '/validation', search: { sample: 'barcode01', view: 'batch', tab: 'nonsense' } })
    })
    expect(currentTab()).toHaveTextContent(WORDS.tabBlast)
    expect(await within(main()).findByRole('region', { name: WORDS.summaryTitle })).toBeInTheDocument()
  })

  it("an unknown sample is the server's sentence with the way back", async () => {
    const detail = 'No sample named "x" in the current results.'
    await renderApp({
      url: '/validation?sample=x',
      answers: answers({ '/samples/x/validation': () => Response.json({ detail }, { status: 404 }) }),
    })
    expect(await within(main()).findByText(detail)).toBeInTheDocument()
    expect(within(main()).getByRole('link', { name: OWN_WORDS.showAllSamples }).getAttribute('href')).toBe('/v2/validation')
    expect(count('/api/v1/samples/x/validation')).toBe(1)
  })

  it('the navigation links the Validation page, which loads at /v2/validation', async () => {
    await renderApp({ url: '/validation?sample=barcode01', answers: answers({ '/samples/barcode01/validation': () => Response.json(fixture('validation', 'one_sample')) }) })
    await within(main()).findAllByRole('article')
    const link = within(screen.getByRole('navigation')).getByRole('link', { name: 'Validation' })
    expect(link.getAttribute('href')).toBe('/v2/validation?sample=barcode01')
    expect(link).toHaveAttribute('aria-current', 'page')
  })
})
