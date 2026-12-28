import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationReadsResponse, ValidationResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

type Row = ValidationResponse['view']['rows'][number]

const populated = fixture('validation', 'populated')
const ok = fixture('validation_reads', 'ok')
const READS = '/samples/barcode01/validation/1773/reads'
const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    '/validation': () => Response.json(populated),
    [READS]: () => Response.json(ok),
    ...extra,
  }
}

/** Render the page and open the per-read section. */
async function openDetail(extra: Answers = {}, url = '/validation') {
  const rendered = await renderApp({ url, answers: answers(extra) })
  await userEvent.click(await within(main()).findByRole('button', { name: WORDS.readsTitle }))
  return rendered
}

const region = () => within(main()).getByRole('region', { name: WORDS.readsTitle })

/** The style attribute of `el` and of every element inside it. */
function styles(el: Element): string {
  return [el, ...el.querySelectorAll('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('ReadDetail', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('the per-read choice is a sample, then one of its BLAST results', async () => {
    // Ruling T9-a: two selects in place of one grouped list, so the page
    // holds one sample's results, not one option per result of the run.
    const unnamed: Row = { ...populated.view.rows[2], key: 'barcode03|99|blast', taxid: 99, species: 'taxid 99', status_rank: 4 }
    const body: ValidationResponse = {
      ...populated,
      view: {
        ...populated.view,
        rows: [...populated.view.rows, unnamed],
        // A sentinel label: the sample select shows the API's words.
        read_groups: populated.view.read_groups.map((g) => (g.sample === 'barcode03' ? { ...g, label: 'SENTINEL barcode03' } : g)),
      },
    }
    const { router } = await openDetail({ '/validation': () => Response.json(body) })
    const group = within(region()).getByRole('group', { name: WORDS.readsChoice })
    const sample = within(group).getByRole('combobox', { name: OWN_WORDS.readsSample })
    const organism = () => within(group).getByRole('combobox', { name: OWN_WORDS.readsOrganism })
    const labels = (select: HTMLElement) => within(select).getAllByRole('option').map((o) => o.textContent)
    expect(labels(sample)).toEqual(['barcode01 (2 species)', 'SENTINEL barcode03', 'barcode05 (1 species)'])
    expect(labels(organism())).toEqual(['Mycobacterium tuberculosis (taxid 1773)', 'Staphylococcus aureus (taxid 1280)'])
    // The first sample's first entry by default, and its detail requested.
    expect(sample).toHaveValue('barcode01')
    expect(organism()).toHaveValue('barcode01|1773|blast')
    expect(await within(region()).findByText(ok.reads.confidence_reasons[0])).toBeInTheDocument()
    expect(count(`/api/v1${READS}`)).toBe(1)
    // A choice is written into the URL as the row's key and requests its detail.
    const aureus = fixture('validation_reads', 'no_reads')
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = String(input).replace(/^\/api\/v1/, '')
      if (path === '/samples/barcode01/validation/1280/reads') return Response.json(aureus)
      if (path === '/samples/barcode03/validation/562/reads') return Response.json(aureus)
      return answers({ '/validation': () => Response.json(body) })[path]()
    })
    await userEvent.selectOptions(organism(), 'barcode01|1280|blast')
    expect(router.state.location.search).toMatchObject({ read: 'barcode01|1280|blast' })
    expect(await within(region()).findByText(aureus.reads.message)).toBeInTheDocument()
    // Another sample chooses its first entry, in status order; the sample
    // shown follows the URL's result.
    await userEvent.selectOptions(sample, 'barcode03')
    expect(router.state.location.search).toMatchObject({ read: 'barcode03|562|blast' })
    expect(sample).toHaveValue('barcode03')
    expect(labels(organism())).toEqual(['Escherichia coli (taxid 562)', 'taxid 99'])
    expect(organism()).toHaveValue('barcode03|562|blast')
  })

  it('the detail shows the confidence level, score and reasons verbatim', async () => {
    // Sentinels no browser could derive from the level and the score.
    const body: ValidationReadsResponse = {
      ...ok, reads: { ...ok.reads, confidence_level_text: 'LEVEL-SENTINEL', confidence_score_text: 'SCORE-SENTINEL' },
    }
    await openDetail({ [READS]: () => Response.json(body) })
    const level = await within(region()).findByText('LEVEL-SENTINEL')
    const block = level.closest('[data-confidence]') as HTMLElement
    expect(block.getAttribute('data-confidence')).toBe('high')
    expect(block).toHaveTextContent(WORDS.confidenceLabel.trim())
    expect(block).toHaveTextContent('(score SCORE-SENTINEL)')
    expect(block.textContent).not.toContain('HIGH')
    expect(block.textContent).not.toContain(ok.reads.confidence_score.toFixed(2))
    expect(within(block).getAllByRole('listitem').map((li) => li.textContent)).toEqual(ok.reads.confidence_reasons)
    // High is neutral and strong, never green; nothing is red.
    expect(block.getAttribute('data-tone')).toBe('neutral')
    expect(block.getAttribute('data-strength')).toBe('strong')
    expect(styles(block)).not.toMatch(/tone-(ok|danger)/)
  })

  it('moderate and low confidence are amber, never red (VAL-102)', async () => {
    for (const level of ['moderate', 'low'] as const) {
      const body: ValidationReadsResponse = {
        ...ok, reads: { ...ok.reads, confidence_level: level, confidence_level_text: `LEVEL-${level}` },
      }
      const { unmount } = await openDetail({ [READS]: () => Response.json(body) })
      const block = (await within(region()).findByText(`LEVEL-${level}`)).closest('[data-confidence]') as HTMLElement
      expect(block.getAttribute('data-confidence')).toBe(level)
      expect(block.getAttribute('data-tone')).toBe('caution')
      expect(block.getAttribute('data-strength')).toBe('plain')
      expect(styles(block)).toMatch(/tone-caution/)
      expect(styles(block)).not.toMatch(/tone-(ok|danger)/)
      unmount()
    }
  })

  it('the confidence call states what it weighs in the sentence the API sends', async () => {
    // A sentinel: the sentence is Python's (VAL-90), never written by the browser.
    const body: ValidationReadsResponse = { ...ok, reads: { ...ok.reads, confidence_help: 'HELP-SENTINEL' } }
    await openDetail({ [READS]: () => Response.json(body) })
    const help = await within(region()).findByText('HELP-SENTINEL')
    expect(help.closest('[data-confidence]')).not.toBeNull()
    expect(ok.reads.confidence_help).toMatch(/heuristic, not a statistical interval/)
  })

  it("the three histograms are drawn from the API's bins", async () => {
    // Each bin's label is drawn as sent; sentinels no browser could derive.
    const body: ValidationReadsResponse = {
      ...ok,
      reads: {
        ...ok.reads,
        histograms: ok.reads.histograms.map((h, j) => ({ ...h, labels: h.counts.map((_n, i) => `BIN-${j}-${i}`) })),
      },
    }
    await openDetail({ [READS]: () => Response.json(body) })
    await within(region()).findByText(ok.reads.confidence_level_text)
    for (const [j, h] of body.reads.histograms.entries()) {
      const table = within(region()).getByRole('table', { name: h.title })
      const rows = within(table).getAllByRole('row').slice(1)
      expect(rows).toHaveLength(h.counts.length)
      expect(rows.map((r) => within(r).getByRole('cell').textContent)).toEqual(h.counts.map((n) => n.toLocaleString('en-US')))
      expect(rows.map((r) => within(r).getByRole('rowheader').textContent)).toEqual(h.counts.map((_n, i) => `BIN-${j}-${i}`))
      expect(within(table).getAllByRole('columnheader')[0]).toHaveTextContent(h.x_label)
    }
    expect(within(region()).getAllByText(WORDS.histogramY).length).toBeGreaterThanOrEqual(3)
  })

  it('the per-read table shows one page and asks for the next', async () => {
    const next: ValidationReadsResponse = {
      ...ok,
      reads: { ...ok.reads, page: { ...ok.reads.page, offset: 50, rows: ok.reads.page.rows.map((r, i) => ({ ...r, qseqid: `next_${i}` })) } },
    }
    await openDetail({ [`${READS}?offset=50`]: () => Response.json(next) })
    const table = await within(region()).findByRole('table', { name: WORDS.readsTableTitle })
    expect(within(table).getAllByRole('row')).toHaveLength(51)
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      WORDS.colRead, WORDS.colBestHit, WORDS.colIdentity, WORDS.colLength, WORDS.colBitscore, WORDS.colEvalue, WORDS.colQcov])
    expect(within(region()).getByText('Reads 1 to 50 of 3,200')).toBeInTheDocument()
    expect(within(region()).getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await userEvent.click(within(region()).getByRole('button', { name: 'Next page' }))
    expect(await within(region()).findByText('next_0')).toBeInTheDocument()
    expect(count(`/api/v1${READS}?offset=50`)).toBe(1)
    expect(within(region()).getByText('Reads 51 to 100 of 3,200')).toBeInTheDocument()
    // The reference subjects as sent.
    const subjects = within(region()).getByRole('table', { name: WORDS.subjectsTitle })
    expect(within(subjects).getAllByRole('row')).toHaveLength(ok.reads.top_subjects.length + 1)
  })

  it('the reads pager never strands a page and writes its numbers with separators', async () => {
    const far: ValidationReadsResponse = { ...ok, reads: { ...ok.reads, page: { ...ok.reads.page, offset: 1000 } } }
    // The results shrank under an open page: offset 1,050 of 40 rows.
    const shrunk: ValidationReadsResponse = {
      ...ok, reads: { ...ok.reads, page: { offset: 1050, limit: 50, total: 40, rows: [] } },
    }
    const first: ValidationReadsResponse = { ...ok, reads: { ...ok.reads, page: { ...ok.reads.page, total: 40, rows: ok.reads.page.rows.slice(0, 40) } } }
    let calls = 0
    await openDetail({
      [READS]: () => Response.json(calls++ === 0 ? far : first),
      [`${READS}?offset=1050`]: () => Response.json(shrunk),
    })
    expect(await within(region()).findByText('Reads 1,001 to 1,050 of 3,200')).toBeInTheDocument()
    await userEvent.click(within(region()).getByRole('button', { name: 'Next page' }))
    // An empty page past the end still offers the way back.
    const previous = await within(region()).findByRole('button', { name: 'Previous page' })
    expect(within(region()).getByRole('table', { name: WORDS.readsTableTitle }).querySelectorAll('tbody tr')).toHaveLength(0)
    expect(previous).toBeEnabled()
    expect(within(region()).getByRole('button', { name: 'Next page' })).toBeDisabled()
  })

  it("the reads error state is a caution alert with the API's message", async () => {
    const error = fixture('validation_reads', 'error')
    await openDetail({ [READS]: () => Response.json(error) })
    const alert = await within(region()).findByRole('alert')
    expect(alert).toHaveTextContent(error.reads.message)
    expect(alert.closest('[data-reads-state]')?.getAttribute('data-reads-state')).toBe('error')
    expect(alert.closest('[data-tone]')?.getAttribute('data-tone')).toBe('caution')
    expect(within(region()).queryByRole('table', { name: WORDS.readsTableTitle })).toBeNull()
  })

  it('a result that leaves the view is stated, and no other result is shown in its place', async () => {
    // Final review F1: falling back to the first entry put another
    // organism's confidence under the chosen one's selection.
    const AUREUS = '/samples/barcode01/validation/1280/reads'
    const without: ValidationResponse = {
      ...populated, view: { ...populated.view, rows: populated.view.rows.filter((r) => r.key !== 'barcode01|1280|blast') },
    }
    let views = 0
    const { router } = await openDetail({
      '/validation': () => Response.json(views++ === 0 ? populated : without),
      [AUREUS]: () => (views <= 1
        ? Response.json(fixture('validation_reads', 'borrowed_coverage'))
        : Response.json({ detail: 'No such result.' }, { status: 404 })),
    }, '/validation?read=barcode01%7C1280%7Cblast')
    const select = within(region()).getByRole('combobox', { name: OWN_WORDS.readsOrganism })
    expect(select).toHaveValue('barcode01|1280|blast')
    await within(region()).findByRole('table', { name: WORDS.readsTableTitle })
    await act(async () => {
      FakeEventSource.instances[0].emit('results.changed')
    })
    expect(await within(region()).findByText(OWN_WORDS.resultGone)).toBeInTheDocument()
    // No detail, no export, and no other result's reads requested.
    expect(within(region()).queryByRole('table', { name: WORDS.readsTableTitle })).toBeNull()
    expect(region().querySelector('[data-confidence]')).toBeNull()
    expect(within(region()).queryByRole('link', { name: /^Export reads/ })).toBeNull()
    expect(count(`/api/v1${READS}`)).toBe(0)
    // Neither select claims a result; the URL keeps the operator's choice.
    const sample = within(region()).getByRole('combobox', { name: OWN_WORDS.readsSample })
    expect(sample).toHaveValue('')
    expect(select).toHaveValue('')
    expect(router.state.location.search).toMatchObject({ read: 'barcode01|1280|blast' })
    // Choosing a sample chooses its first entry, which is then shown.
    await userEvent.selectOptions(sample, 'barcode01')
    expect(router.state.location.search).toMatchObject({ read: 'barcode01|1773|blast' })
    expect(await within(region()).findByText(ok.reads.confidence_reasons[0])).toBeInTheDocument()
    expect(within(region()).queryByText(OWN_WORDS.resultGone)).toBeNull()
    expect(count(`/api/v1${READS}`)).toBe(1)
  })

  it('the detail heading names the organism and the sample of the result shown', async () => {
    await openDetail()
    const heading = await within(region()).findByRole('heading', { name: WORDS.readsHeading('Mycobacterium tuberculosis', 'barcode01') })
    expect(heading).toHaveTextContent('Mycobacterium tuberculosis (barcode01)')
  })

  it("the sampled note is the API's", async () => {
    const sampled = fixture('validation_reads', 'sampled')
    await openDetail({ [READS]: () => Response.json(sampled) })
    expect(await within(region()).findByText(sampled.reads.sampled_note!)).toBeInTheDocument()
  })

  it('the reads export link names the organism', async () => {
    await openDetail()
    const link = within(region()).getByRole('link', { name: /^Export reads \(TSV\)/ })
    expect(link).toHaveAccessibleName('Export reads (TSV): Mycobacterium tuberculosis (taxid 1773)')
    expect(link.getAttribute('href')).toBe(`/api/v1${READS}/export`)
  })
})
