import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView, WatchlistEntryView } from '../api/client'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { emitEvent, jobAs, showWatchlist, watchlistMain as main, watchlistView as view } from '../test/watchlist'
import { OWN_WORDS, WORDS } from './words'

const polite = () => screen.getByRole('status', { name: OWN_WORDS.verifyNotices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.verifyNotices })
const verifyAll = () => within(main()).getByRole('button', { name: WORDS.verifyAll })
const databases = () => within(main()).getByRole('group', { name: OWN_WORDS.databasesGroup })
const started = (id: string) => ({ job: { ...fixture('watchlist_job_started', 'verify').job, id } })

function rowOf(entry: WatchlistEntryView): HTMLElement {
  const row = main().querySelector<HTMLElement>(`tr[data-entry-id="${entry.entry_id}"]`)
  if (row === null) throw new Error(`no row for ${entry.name}`)
  return row
}

describe('Verify Taxonomy IDs', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('Verify follows the job with progress and Cancel; no database chosen states why', async () => {
    let job: JobView = jobAs('watchlist_verify_running', 'ver1')
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/verify': (_url, init) => {
        const body = JSON.parse(String(init.body)) as { databases: string[] }
        return body.databases.length === 0
          ? Response.json(fixture('watchlist_job_refusal', 'no_databases'), { status: 409 })
          : Response.json(started('ver1'), { status: 202 })
      },
      'GET /jobs/ver1': () => Response.json(job),
      'POST /jobs/ver1/cancel': () => Response.json(job, { status: 202 }),
    })
    // The Databases choice: both ticked, as in Dash.
    const ncbi = within(databases()).getByRole('checkbox', { name: WORDS.ncbi })
    const gtdb = within(databases()).getByRole('checkbox', { name: WORDS.gtdb })
    expect(ncbi).toBeChecked()
    expect(gtdb).toBeChecked()
    expect(verifyAll()).toHaveAttribute('title', WORDS.verifyAllTitle)

    fireEvent.click(verifyAll())
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/verify').map((r) => r.body))
      .toEqual([{ scope: 'all', databases: ['ncbi', 'gtdb'] }]))
    await waitFor(() => expect(within(polite()).getByText(job.progress_text as string)).toBeInTheDocument())
    // While it runs, no second verification can be asked for.
    expect(verifyAll()).toBeDisabled()

    fireEvent.click(within(polite()).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(requests(fetch, 'POST /jobs/ver1/cancel')).toHaveLength(1))
    job = jobAs('watchlist_verify_cancelled', 'ver1')
    await emitEvent('job.done')
    await waitFor(() => expect(within(polite()).getByText(job.outcome_text as string)).toBeInTheDocument())
    expect(within(polite()).queryByRole('button', { name: WORDS.cancel })).toBeNull()
    expect(verifyAll()).not.toBeDisabled()

    // No database chosen: the request is sent and the server says why nothing started.
    fireEvent.click(ncbi)
    fireEvent.click(gtdb)
    fireEvent.click(verifyAll())
    const refusal = fixture('watchlist_job_refusal', 'no_databases')
    await waitFor(() => expect(within(assertive()).getByText(refusal.detail)).toBeInTheDocument())
    expect(within(assertive()).getByText(refusal.title)).toBeInTheDocument()
    expect(requests(fetch, 'POST /watchlist/verify')[1].body).toEqual({ scope: 'all', databases: [] })
  })

  it('a done verification states its outcome and the page is read again', async () => {
    const done = jobAs('watchlist_verify_done', 'ver2')
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/verify': json(started('ver2'), 202),
      'GET /jobs/ver2': json(done),
    })
    const reads = requests(fetch, 'GET /watchlist').length
    fireEvent.click(verifyAll())
    await waitFor(() => expect(within(polite()).getByText(done.outcome_text as string)).toBeInTheDocument())
    await waitFor(() => expect(requests(fetch, 'GET /watchlist').length).toBeGreaterThan(reads))
  })

  it('a refusal while another verification runs states why', async () => {
    const busy = fixture('watchlist_job_refusal', 'busy')
    await showWatchlist(view('default'), { 'POST /watchlist/verify': json(busy, 409) })
    fireEvent.click(verifyAll())
    await waitFor(() => expect(within(assertive()).getByText(busy.detail)).toBeInTheDocument())
  })

  it("a row's Verify sends its entry id and the chosen databases", async () => {
    const body = view('default')
    const entry = body.entries[0]
    const { fetch } = await showWatchlist(body, {
      'POST /watchlist/verify': json(started('ver3'), 202),
      'GET /jobs/ver3': json(jobAs('watchlist_verify_running', 'ver3')),
    })
    fireEvent.click(within(databases()).getByRole('checkbox', { name: WORDS.gtdb }))
    const verify = within(rowOf(entry)).getByRole('button', { name: OWN_WORDS.verifyEntry(entry.name) })
    expect(verify).toHaveAttribute('title', WORDS.verifyTitle(entry.name))
    expect(verify.textContent).toBe(WORDS.verify)
    fireEvent.click(verify)
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/verify').map((r) => r.body))
      .toEqual([{ scope: 'entries', entry_ids: [entry.entry_id], databases: ['ncbi'] }]))
    // Every Verify waits while the verification runs.
    await waitFor(() => expect(within(rowOf(entry)).getByRole('button', { name: OWN_WORDS.verifyEntry(entry.name) })).toBeDisabled())
  })

  it('the validated badge opens the verification details; Close returns the focus', async () => {
    const body = view('default')
    const checked = body.entries.find((e) => e.verification !== null) as WatchlistEntryView
    const unchecked = body.entries.find((e) => e.verification === null) as WatchlistEntryView
    checked.verification = {
      scientific_name: 'SENTINEL sciname', common_name: 'SENTINEL common', rank: 'species',
      lineage: ['Bacteria', 'Pseudomonadota'], ncbi_link: 'https://ncbi.example/263', gtdb_link: null,
      gtdb_taxonomy: 'd__Bacteria;s__X', date: '2026-12-03T10:00:00',
    }
    await showWatchlist(body)
    expect(within(rowOf(unchecked)).queryByRole('button', { name: new RegExp(unchecked.validation_label) })).toBeNull()
    expect(within(rowOf(unchecked)).getByText(unchecked.validation_label)).toBeInTheDocument()
    const badge = within(rowOf(checked)).getByRole('button', { name: new RegExp(checked.validation_label.replace(/[()]/g, '.')) })
    badge.focus()
    fireEvent.click(badge)
    const dialog = await screen.findByRole('dialog', { name: WORDS.detailsTitle })
    expect(within(dialog).getByRole('heading', { name: checked.name })).toBeInTheDocument()
    for (const text of [WORDS.apiVerifiedName, 'SENTINEL sciname', WORDS.detailsCommonName, 'SENTINEL common',
      WORDS.taxonomicRank, 'species', 'Bacteria', 'Pseudomonadota', 'd__Bacteria;s__X', '2026-12-03T10:00:00']) {
      expect(dialog.textContent).toContain(text)
    }
    const link = within(dialog).getByRole('link', { name: WORDS.ncbiTaxonomy })
    expect(link).toHaveAttribute('href', 'https://ncbi.example/263')
    expect(within(dialog).queryByRole('link', { name: WORDS.gtdb })).toBeNull()
    expect(await axeViolations(dialog)).toEqual([])
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.close }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(badge))
  })

  it('a running verification is found again after leaving the page and coming back', async () => {
    let job: JobView = jobAs('watchlist_verify_running', 'ver5')
    const { fetch, router } = await showWatchlist(view('default'), {
      'POST /watchlist/verify': json(started('ver5'), 202),
      'GET /jobs/ver5': () => Response.json(job),
    })
    fireEvent.click(verifyAll())
    await waitFor(() => expect(within(polite()).getByText(job.progress_text as string)).toBeInTheDocument())
    await act(async () => { await router.navigate({ to: '/reports' }) })
    expect(screen.queryByRole('button', { name: WORDS.verifyAll })).toBeNull()
    await act(async () => { await router.navigate({ to: '/watchlist' }) })
    await within(main()).findByRole('table', { name: WORDS.tableTitle })
    // The page holds the job above the route: progress and Cancel, and no second Verify.
    await waitFor(() => expect(within(polite()).getByText(job.progress_text as string)).toBeInTheDocument())
    expect(within(polite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
    expect(verifyAll()).toBeDisabled()
    expect(requests(fetch, 'POST /watchlist/verify')).toHaveLength(1)
    job = jobAs('watchlist_verify_done', 'ver5')
    await emitEvent('job.done')
    await waitFor(() => expect(within(polite()).getByText(job.outcome_text as string)).toBeInTheDocument())
  })

  it('a page opened while a verification or an import runs takes them up from GET /jobs', async () => {
    let verify: JobView = { ...jobAs('watchlist_verify_running', 'ver6') }
    const importing: JobView = { ...jobAs('watchlist_import_done', 'imp6'), state: 'running', ended_at: null, outcome_text: null }
    const list = {
      jobs: [
        { ...jobAs('watchlist_verify_done', 'old-verify') },
        verify,
        importing,
        { ...jobAs('watchlist_lookup_done', 'lk6'), state: 'running', ended_at: null },
      ],
    }
    const { fetch } = await showWatchlist(view('default'), {
      'GET /jobs': json(list),
      'GET /jobs/ver6': () => Response.json(verify),
      'GET /jobs/imp6': json(importing),
    })
    await waitFor(() => expect(within(polite()).getByText(verify.progress_text as string)).toBeInTheDocument())
    expect(within(polite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
    expect(verifyAll()).toBeDisabled()
    expect(requests(fetch, 'GET /jobs')).toHaveLength(1)
    // The import is taken up too: no second import can be chosen while it runs.
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.filesTitle }))
    const files = within(main()).getByRole('region', { name: WORDS.filesTitle })
    expect(within(files).getByLabelText(WORDS.importYaml)).toBeDisabled()
    const importNotices = screen.getByRole('status', { name: OWN_WORDS.importNotices })
    expect(within(importNotices).getByText(importing.progress_text as string)).toBeInTheDocument()

    verify = jobAs('watchlist_verify_done', 'ver6')
    await emitEvent('job.done')
    await waitFor(() => expect(within(polite()).getByText(verify.outcome_text as string)).toBeInTheDocument())
  })

  it('has no axe violations with a verification running', async () => {
    await showWatchlist(view('default'), {
      'POST /watchlist/verify': json(started('ver4'), 202),
      'GET /jobs/ver4': json(jobAs('watchlist_verify_running', 'ver4')),
    })
    fireEvent.click(verifyAll())
    await waitFor(() => expect(within(polite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument())
    expect(await axeViolations(main())).toEqual([])
  })
})
