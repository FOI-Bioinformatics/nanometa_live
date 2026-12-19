import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView, PreparationResponse } from '../api/client'
import { PAGER_WORDS } from '../components/pagerWords'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { json, requests, serve, type Routes } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const view = (name: string): PreparationResponse => structuredClone(fixture('preparation', name))
const job = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
const started = (name: string, id: string) => ({ job: { ...fixture('preparation_job_started', name).job, id } })

function shell(extra: Routes): Routes {
  return {
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    'GET /jobs': json({ jobs: [] }),
    'GET /preparation/genomes/unrecognised': json(fixture('preparation_unrecognised', 'none')),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const section = () => within(main()).getByRole('region', { name: WORDS.genomesTitle })
const rows = () => within(section()).getByRole('list', { name: OWN_WORDS.genomeRows })
const rowOf = (name: string) => within(within(rows()).getByText(name).closest('li') as HTMLElement)
const genomePolite = () => within(section()).getByRole('status', { name: OWN_WORDS.genomeNotices })
const genomeAssertive = () => within(section()).getByRole('alert', { name: OWN_WORDS.genomeNotices })
const downloadPolite = () => within(section()).getByRole('status', { name: OWN_WORDS.downloadNotices })

async function show(body: PreparationResponse | ((url: URL) => PreparationResponse), extra: Routes = {}, url = '/preparation') {
  const answer = typeof body === 'function' ? (u: URL) => Response.json(body(u)) : json(body)
  const fetch = serve(shell({ 'GET /preparation': answer, ...extra }))
  const result = await renderApp({ url })
  await within(main()).findByRole('region', { name: WORDS.genomesTitle })
  return { ...result, fetch }
}

describe('Reference genomes', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('counts and one page of the missing or present list come from the response; paging is sent to the server', async () => {
    const missing = view('default')
    const genomes = missing.genomes as NonNullable<PreparationResponse['genomes']>
    genomes.pages = 2
    const present = view('default')
    present.genomes = { ...(view('running').genomes as NonNullable<PreparationResponse['genomes']>), pages: 1 }
    const { fetch, router } = await show((u) => (u.searchParams.get('show') === 'present' ? present : missing))

    const counts = within(section()).getByRole('list', { name: OWN_WORDS.genomeCounts })
    const c = genomes.counts
    expect(within(counts).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      `${c.present}${WORDS.downloaded}`, `${c.missing}${WORDS.missing}`, `${c.with_blast}${WORDS.withBlast}`, c.size_text,
    ])
    expect(within(section()).getByRole('button', { name: WORDS.missingGenomes })).toHaveAttribute('aria-pressed', 'true')
    expect(within(rows()).getAllByRole('listitem')).toHaveLength(genomes.rows.length)
    for (const row of genomes.rows) {
      expect(rowOf(row.name).getByText(WORDS.taxidOf(row.genome_taxid).trim())).toBeInTheDocument()
      expect(rowOf(row.name).getByText(WORDS.notDownloaded)).toBeInTheDocument()
    }

    // The page is the server's: Next asks for page 2 of the same list.
    expect(within(section()).getByText(PAGER_WORDS.pageOf(1, 2))).toBeInTheDocument()
    fireEvent.click(within(section()).getByRole('button', { name: PAGER_WORDS.nextPage }))
    await waitFor(() => expect(requests(fetch, 'GET /preparation').some((r) => r.url.searchParams.get('page') === '2')).toBe(true))
    expect(router.state.location.search).toMatchObject({ genome_page: '2' })

    // The present list is asked for from its first page.
    fireEvent.click(within(section()).getByRole('button', { name: WORDS.downloadedGenomes }))
    await waitFor(() => expect(within(rows()).getByText('Bacillus anthracis')).toBeInTheDocument())
    const last = requests(fetch, 'GET /preparation').at(-1) as { url: URL }
    expect(last.url.searchParams.get('show')).toBe('present')
    expect(last.url.searchParams.get('page')).toBeNull()
    expect(within(section()).getByRole('button', { name: WORDS.downloadedGenomes })).toHaveAttribute('aria-pressed', 'true')
    const anthracis = rowOf('Bacillus anthracis')
    expect(anthracis.getByText('GTDB')).toBeInTheDocument()
    expect(anthracis.getByText('GCF_004005020.1')).toBeInTheDocument()
    expect(anthracis.getByText(WORDS.blastDb)).toBeInTheDocument()
    expect(rowOf('Francisella tularensis').getByText(OWN_WORDS.noBlastDb)).toBeInTheDocument()
    expect(within(section()).queryByText(PAGER_WORDS.pageOf(1, 1))).toBeNull()
    expect(await axeViolations(section())).toEqual([])
  })

  it('an empty list states the server\'s sentence', async () => {
    const body = view('empty')
    await show(body)
    expect(within(section()).getByText(body.genomes?.empty_sentence as string)).toBeInTheDocument()
    expect(within(section()).queryByRole('list', { name: OWN_WORDS.genomeRows })).toBeNull()
  })

  it('a row\'s Download starts a job; offline states why and starts none', async () => {
    const done = job('genome_download_done', 'g1')
    const { fetch } = await show(view('default'), {
      'POST /preparation/genomes/download': () => Response.json(started('genome_download', 'g1'), { status: 202 }),
      'GET /jobs/g1': () => Response.json(done),
    })
    const before = requests(fetch, 'GET /preparation').length
    fireEvent.click(rowOf('Yersinia pestis').getByRole('button', { name: OWN_WORDS.downloadOf('Yersinia pestis') }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/download').map((r) => r.body))
      .toEqual([{ genome_taxid: 632 }]))
    await within(downloadPolite()).findByText(done.outcome_text as string)
    // The job's end reads the page again.
    await waitFor(() => expect(requests(fetch, 'GET /preparation').length).toBeGreaterThan(before))
  })

  it('offline: the Download controls state why and send nothing', async () => {
    const body = view('offline')
    const { fetch } = await show(body)
    expect(within(section()).getByText(WORDS.offlineDownload)).toBeInTheDocument()
    for (const row of body.genomes?.rows ?? []) {
      const button = rowOf(row.name).getByRole('button', { name: OWN_WORDS.downloadOf(row.name) })
      expect(button).toBeDisabled()
      fireEvent.click(button)
    }
    expect(requests(fetch, 'POST /preparation/genomes/download')).toHaveLength(0)
  })

  it('Delete one asks for confirmation; Delete all states what it deletes and sends the count it showed; a count_changed refusal shows the new count', async () => {
    const body = view('default')
    body.genomes = view('running').genomes
    const deleteAll = body.delete_all as NonNullable<PreparationResponse['delete_all']>
    let changed = true
    const { fetch } = await show(body, {
      'DELETE /preparation/genomes/4005020': json(fixture('preparation_changed', 'deleted_one')),
      'DELETE /preparation/genomes': () => (changed
        ? Response.json(fixture('preparation_refusal', 'count_changed'), { status: 409 })
        : Response.json(fixture('preparation_changed', 'deleted_all'))),
    })
    const deleteOne = () => rowOf('Bacillus anthracis').getByRole('button', { name: OWN_WORDS.deleteOf('Bacillus anthracis') })
    fireEvent.click(deleteOne())
    let dialog = await screen.findByRole('dialog', { name: WORDS.deleteGenome })
    expect(dialog).toHaveTextContent(OWN_WORDS.deleteOneText('Bacillus anthracis', 4005020))
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.deleteGenome })).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(deleteOne()))
    expect(requests(fetch, 'DELETE /preparation/genomes/4005020')).toHaveLength(0)

    fireEvent.click(deleteOne())
    dialog = await screen.findByRole('dialog', { name: WORDS.deleteGenome })
    fireEvent.click(within(dialog).getByRole('button', { name: OWN_WORDS.deleteConfirm }))
    await within(genomePolite()).findByText(fixture('preparation_changed', 'deleted_one').sentence)
    expect(requests(fetch, 'DELETE /preparation/genomes/4005020')).toHaveLength(1)

    // Delete all states what it deletes, and sends the count it showed.
    const removeAll = () => within(section()).getByRole('button', { name: WORDS.removeAll })
    fireEvent.click(removeAll())
    dialog = await screen.findByRole('dialog', { name: WORDS.removeAllTitle })
    expect(within(dialog).getByText(deleteAll.sentence)).toBeInTheDocument()
    expect(within(dialog).getByText(WORDS.removeAllNote)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.removeAll }))
    await within(genomeAssertive()).findByText(fixture('preparation_refusal', 'count_changed').detail)
    expect(requests(fetch, 'DELETE /preparation/genomes').map((r) => r.url.searchParams.get('count'))).toEqual([String(deleteAll.count)])
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.removeAllTitle })).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(removeAll()))

    changed = false
    fireEvent.click(removeAll())
    dialog = await screen.findByRole('dialog', { name: WORDS.removeAllTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.removeAll }))
    await within(genomePolite()).findByText(fixture('preparation_changed', 'deleted_all').sentence)
  })

  it('delete controls state the refusal while a run is active', async () => {
    const body = view('running')
    const { fetch } = await show(body)
    expect(within(section()).getByText(body.delete_refused as string)).toBeInTheDocument()
    expect(within(section()).getByRole('button', { name: WORDS.removeAll })).toBeDisabled()
    for (const row of body.genomes?.rows ?? []) {
      const button = rowOf(row.name).getByRole('button', { name: OWN_WORDS.deleteOf(row.name) })
      expect(button).toBeDisabled()
      fireEvent.click(button)
    }
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(requests(fetch, 'DELETE /preparation/genomes/4005020')).toHaveLength(0)
  })

  it('a genome download running on the server is taken up when the page opens', async () => {
    const running: JobView = { ...job('preparation_running', 'g9'), kind: 'genome_download', progress_text: 'SENTINEL fetching' }
    await show(view('default'), {
      'GET /jobs': json({ jobs: [running] }),
      'GET /jobs/g9': () => Response.json(running),
    })
    await within(downloadPolite()).findByText('SENTINEL fetching')
    expect(within(downloadPolite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
  })

  it('a genome delete makes the Watchlist page read its Genome/BLAST column again', async () => {
    // A delete is answered within the request: no job.done follows and the
    // server announces nothing, so the delete itself marks the Watchlist stale.
    const body = view('default')
    body.genomes = view('running').genomes
    const fetch = serve(shell({
      'GET /preparation': json(body),
      'GET /watchlist': json(fixture('watchlist', 'default')),
      'DELETE /preparation/genomes/4005020': json(fixture('preparation_changed', 'deleted_one')),
      'DELETE /preparation/genomes': json(fixture('preparation_changed', 'deleted_all')),
    }))
    const { router } = await renderApp({ url: '/watchlist' })
    await waitFor(() => expect(requests(fetch, 'GET /watchlist')).toHaveLength(1))
    const visitWatchlist = async (reads: number) => {
      await act(async () => { await router.navigate({ to: '/watchlist' } as never) })
      await waitFor(() => expect(requests(fetch, 'GET /watchlist')).toHaveLength(reads))
    }

    await act(async () => { await router.navigate({ to: '/preparation' } as never) })
    await within(main()).findByRole('region', { name: WORDS.genomesTitle })
    fireEvent.click(rowOf('Bacillus anthracis').getByRole('button', { name: OWN_WORDS.deleteOf('Bacillus anthracis') }))
    let dialog = await screen.findByRole('dialog', { name: WORDS.deleteGenome })
    fireEvent.click(within(dialog).getByRole('button', { name: OWN_WORDS.deleteConfirm }))
    await within(genomePolite()).findByText(fixture('preparation_changed', 'deleted_one').sentence)
    await visitWatchlist(2)

    await act(async () => { await router.navigate({ to: '/preparation' } as never) })
    await within(main()).findByRole('region', { name: WORDS.genomesTitle })
    fireEvent.click(within(section()).getByRole('button', { name: WORDS.removeAll }))
    dialog = await screen.findByRole('dialog', { name: WORDS.removeAllTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.removeAll }))
    await within(genomePolite()).findByText(fixture('preparation_changed', 'deleted_all').sentence)
    await visitWatchlist(3)
  })
})
