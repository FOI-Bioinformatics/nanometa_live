import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationReadsResponse, ValidationResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { WORDS } from './words'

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

  it('the per-read selector lists BLAST results grouped by sample', async () => {
    const unnamed: Row = { ...populated.view.rows[2], key: 'barcode03|99|blast', taxid: 99, species: 'taxid 99', status_rank: 4 }
    const body: ValidationResponse = { ...populated, view: { ...populated.view, rows: [...populated.view.rows, unnamed] } }
    const { router } = await openDetail({ '/validation': () => Response.json(body) })
    const select = within(region()).getByRole('combobox', { name: WORDS.readsChoice })
    const options = within(select).getAllByRole('option')
    expect(options.map((o) => [o.textContent, (o as HTMLOptionElement).disabled])).toEqual([
      ['-- barcode01 (2 species) --', true],
      ['Mycobacterium tuberculosis (taxid 1773)', false],
      ['Staphylococcus aureus (taxid 1280)', false],
      ['-- barcode03 (1 species) --', true],
      ['Escherichia coli (taxid 562)', false],
      ['taxid 99', false],
      ['-- barcode05 (1 species) --', true],
      ['Francisella tularensis (taxid 263)', false],
    ])
    // The first entry by default, and its detail requested.
    expect(select).toHaveValue('barcode01|1773|blast')
    expect(await within(region()).findByText(ok.reads.confidence_reasons[0])).toBeInTheDocument()
    expect(count(`/api/v1${READS}`)).toBe(1)
    // A choice is written into the URL as the row's key and requests its detail.
    const aureus = fixture('validation_reads', 'no_reads')
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = String(input).replace(/^\/api\/v1/, '')
      if (path === '/samples/barcode01/validation/1280/reads') return Response.json(aureus)
      return answers({ '/validation': () => Response.json(body) })[path]()
    })
    await userEvent.selectOptions(select, 'barcode01|1280|blast')
    expect(router.state.location.search).toMatchObject({ read: 'barcode01|1280|blast' })
    expect(await within(region()).findByText(aureus.reads.message)).toBeInTheDocument()
  })

  it('the detail shows the confidence level, score and reasons verbatim', async () => {
    await openDetail()
    const block = (await within(region()).findByText(ok.reads.confidence_level_text)).closest('[data-confidence]') as HTMLElement
    expect(block.getAttribute('data-confidence')).toBe('high')
    expect(block).toHaveTextContent(WORDS.confidenceLabel.trim())
    expect(block).toHaveTextContent(`(score ${ok.reads.confidence_score_text})`)
    expect(within(block).getAllByRole('listitem').map((li) => li.textContent)).toEqual(ok.reads.confidence_reasons)
    // High is neutral and strong, never green; nothing is red.
    expect(block.getAttribute('data-tone')).toBe('neutral')
    expect(block.getAttribute('data-strength')).toBe('strong')
    expect(styles(block)).not.toMatch(/tone-(ok|danger)/)
  })

  it("the three histograms are drawn from the API's bins", async () => {
    await openDetail()
    await within(region()).findByText(ok.reads.confidence_level_text)
    for (const h of ok.reads.histograms) {
      const table = within(region()).getByRole('table', { name: h.title })
      const rows = within(table).getAllByRole('row').slice(1)
      expect(rows).toHaveLength(h.counts.length)
      expect(rows.map((r) => within(r).getByRole('cell').textContent)).toEqual(h.counts.map((n) => n.toLocaleString('en-US')))
      expect(within(table).getAllByRole('columnheader')[0]).toHaveTextContent(h.x_label)
    }
    // A bin is labelled by its edges, to the decimals its width needs.
    const length = within(region()).getByRole('table', { name: ok.reads.histograms[1].title })
    expect(within(length).getAllByRole('rowheader')[0]).toHaveTextContent(/^400-520$/)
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
