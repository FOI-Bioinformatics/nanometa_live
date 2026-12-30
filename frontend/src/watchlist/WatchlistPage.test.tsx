import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { WatchlistEntryView, WatchlistResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { PAGER_WORDS } from '../components/pagerWords'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { held, json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const view = (name: string): WatchlistResponse => structuredClone(fixture('watchlist', name))

/** The shell's routes and the watchlist page's, by "METHOD /path". */
function shell(extra: Routes): Routes {
  return {
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  }
}

async function show(body: WatchlistResponse, extra: Routes = {}, url = '/watchlist') {
  const fetch = serve(shell({ 'GET /watchlist': json(body), ...extra }))
  const result = await renderApp({ url })
  await within(main()).findByRole('heading', { level: 1, name: WORDS.page })
  await within(main()).findByRole('table', { name: WORDS.tableTitle })
  return { ...result, fetch }
}

const main = () => screen.getByRole('main')
const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.notices })
/** The table row of one entry (rows carry the entry's id). */
function rowOf(entry: WatchlistEntryView): HTMLElement {
  const row = main().querySelector<HTMLElement>(`tr[data-entry-id="${entry.entry_id}"]`)
  if (row === null) throw new Error(`no row for ${entry.name}`)
  return row
}
const reads = (fetch: ReturnType<typeof serve>) => requests(fetch, 'GET /watchlist')

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

describe('WatchlistPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('the Watchlist link opens the page and keeps the selected sample', async () => {
    serve(shell({ 'GET /watchlist': json(view('default')) }))
    const { router } = await renderApp({ url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(within(nav).getByRole('group', { name: 'Set-up' })).getByRole('link', { name: 'Watchlist' })
    expect(link.getAttribute('href')).toBe('/v2/watchlist?sample=barcode02')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(link)
    expect(await within(main()).findByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/watchlist')
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
  })

  it('the stats and the quick-start lists come from the response', async () => {
    const body = view('default')
    body.stats = { total: 901, active: 902, validated: 903, critical: 904, high: 905, moderate: 906, low: 907 }
    body.lists[0].name = 'SENTINEL list one'
    body.lists[0].description = 'SENTINEL description one'
    await show(body)
    const stats = within(main()).getByRole('group', { name: OWN_WORDS.stats })
    for (const n of [901, 902, 903]) expect(within(stats).getByText(String(n))).toBeInTheDocument()
    expect(within(stats).getByText(WORDS.critical(904))).toHaveAttribute('title', WORDS.criticalTitle)
    expect(within(stats).getByText(WORDS.high(905))).toBeInTheDocument()
    expect(within(stats).getByText(WORDS.moderate(906))).toBeInTheDocument()
    expect(within(stats).getByText(WORDS.low(907))).toBeInTheDocument()

    const quick = within(main()).getByRole('region', { name: WORDS.quickStartTitle })
    expect(within(quick).getByText(WORDS.quickStartHelp)).toBeInTheDocument()
    const buttons = within(quick).getAllByRole('button')
    // The built-in lists, in the order sent; the operator's own lists are not quick-start lists.
    expect(buttons.map((b) => b.textContent)).toEqual(
      body.lists.filter((l) => l.kind === 'builtin').map((l) => l.name))
    const one = within(quick).getByRole('button', { name: 'SENTINEL list one' })
    expect(one).toHaveAttribute('aria-pressed', 'true')
    expect(one).toHaveAttribute('title', 'SENTINEL description one')
    expect(within(quick).getByText('SENTINEL description one')).toBeInTheDocument()
    expect(within(quick).getByRole('button', { name: body.lists[1].name })).toHaveAttribute('aria-pressed', 'false')
  })

  it('a quick-start button sends its wanted state', async () => {
    const before = view('default')
    const after = view('default')
    after.lists[1].enabled = true
    let current = before
    const { fetch } = await show(before, {
      'GET /watchlist': () => Response.json(current),
      'PUT /watchlist/lists/foodborne': () => { current = after; return Response.json(fixture('watchlist_changed', 'list_on')) },
      'PUT /watchlist/lists/clinical_pathogens': json(fixture('watchlist_changed', 'list_on')),
    })
    const quick = within(main()).getByRole('region', { name: WORDS.quickStartTitle })
    fireEvent.click(within(quick).getByRole('button', { name: before.lists[1].name }))
    await waitFor(() => expect(within(polite()).getByText(fixture('watchlist_changed', 'list_on').sentence)).toBeInTheDocument())
    expect(requests(fetch, 'PUT /watchlist/lists/foodborne').map((r) => r.body)).toEqual([{ enabled: true }])
    // The page is read again after the change, and shows the list as on.
    await waitFor(() => expect(within(quick).getByRole('button', { name: before.lists[1].name })).toHaveAttribute('aria-pressed', 'true'))
    fireEvent.click(within(quick).getByRole('button', { name: before.lists[0].name }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/lists/clinical_pathogens')).toHaveLength(1))
    expect(requests(fetch, 'PUT /watchlist/lists/clinical_pathogens')[0].body).toEqual({ enabled: false })
  })

  it('search and paging are sent to the server; the table draws only the page', async () => {
    const first = view('default')
    const second = view('second_page')
    const matched = view('no_match')
    const { fetch, router } = await show(first, {
      'GET /watchlist': (url) => Response.json(url.searchParams.get('page') === '2' ? second
        : url.searchParams.get('q') ? matched : first),
    })
    const table = within(main()).getByRole('table', { name: WORDS.tableTitle })
    // One row per entry sent (the header row apart), never more.
    expect(within(table).getAllByRole('row')).toHaveLength(first.entries.length + 1)
    expect(within(main()).getByText(PAGER_WORDS.pageOf(1, 2))).toBeInTheDocument()

    fireEvent.click(within(main()).getByRole('button', { name: PAGER_WORDS.nextPage }))
    await waitFor(() => expect(within(main()).getByText(PAGER_WORDS.pageOf(2, 2))).toBeInTheDocument())
    expect(reads(fetch).at(-1)?.url.searchParams.get('page')).toBe('2')
    expect(router.state.location.search).toMatchObject({ page: '2' })
    // A new key is a new answer: the table is drawn again from it.
    expect(within(within(main()).getByRole('table', { name: WORDS.tableTitle })).getAllByRole('row'))
      .toHaveLength(second.entries.length + 1)
    expect(within(main()).getByRole('button', { name: PAGER_WORDS.nextPage })).toBeDisabled()

    // A search is sent when it is submitted, and starts again at the first page.
    const search = within(main()).getByRole('searchbox', { name: OWN_WORDS.search })
    expect(search).toHaveAttribute('placeholder', WORDS.searchPlaceholder)
    fireEvent.change(search, { target: { value: 'no such organism' } })
    fireEvent.submit(search.closest('form') as HTMLFormElement)
    await waitFor(() => expect(within(main()).getByText(matched.empty_sentence as string)).toBeInTheDocument())
    const last = reads(fetch).at(-1)?.url.searchParams
    expect(last?.get('q')).toBe('no such organism')
    expect(last?.get('page')).toBeNull()
  })

  it('Enable All and Disable All send every entry with the wanted state', async () => {
    const body = view('default')
    const changed = fixture('watchlist_changed', 'entries_off')
    const { fetch } = await show(body, { 'PUT /watchlist/entries/enabled': json(changed) })
    const enable = within(main()).getByRole('button', { name: WORDS.enableAll })
    // Ruling K: the titles say the buttons act on every organism, not the listed rows.
    expect(enable).toHaveAttribute('title', OWN_WORDS.enableAllTitle)
    expect(within(main()).getByRole('button', { name: WORDS.disableAll })).toHaveAttribute('title', OWN_WORDS.disableAllTitle)
    // Enable All asks nothing.
    fireEvent.click(enable)
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/entries/enabled')).toHaveLength(1))
    expect(screen.queryByRole('dialog')).toBeNull()
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.disableAll }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.disableAll })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.disableAll }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/entries/enabled')).toHaveLength(2))
    // Controller ruling B: every entry, as Dash's buttons act, whatever the search shows.
    expect(requests(fetch, 'PUT /watchlist/entries/enabled').map((r) => r.body))
      .toEqual([{ all: true, enabled: true }, { all: true, enabled: false }])
    await waitFor(() => expect(within(polite()).getByText(changed.sentence)).toBeInTheDocument())
  })

  it('Disable All asks first, stating how many switched-on organisms stop being screened (ruling K)', async () => {
    // Under a search: the sentence counts every switched-on organism, which the server states.
    const body = view('default')
    body.disable_all_sentence = 'SENTINEL 31 organisms stop being screened'
    const { fetch } = await show(body, {}, '/watchlist?q=no%20such%20organism')
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.disableAll }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.disableAll })
    expect(within(dialog).getByText('SENTINEL 31 organisms stop being screened')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.disableAll })).toBeNull())
    expect(requests(fetch, 'PUT /watchlist/entries/enabled')).toHaveLength(0)
    expect(document.activeElement).toBe(within(main()).getByRole('button', { name: WORDS.disableAll }))
  })

  it("an entry's switch sends its id and the wanted state", async () => {
    const body = view('default')
    const on = body.entries.find((e) => e.enabled) as WatchlistEntryView
    const off = body.entries.find((e) => !e.enabled) as WatchlistEntryView
    const { fetch } = await show(body, { 'PUT /watchlist/entries/enabled': json(fixture('watchlist_changed', 'entries_off')) })
    const onSwitch = within(rowOf(on)).getByRole('switch', { name: OWN_WORDS.screen(on.name) })
    expect(onSwitch).toBeChecked()
    fireEvent.click(onSwitch)
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/entries/enabled')).toHaveLength(1))
    fireEvent.click(within(rowOf(off)).getByRole('switch', { name: OWN_WORDS.screen(off.name) }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/entries/enabled')).toHaveLength(2))
    expect(requests(fetch, 'PUT /watchlist/entries/enabled').map((r) => r.body)).toEqual([
      { entry_ids: [on.entry_id], enabled: false },
      { entry_ids: [off.entry_id], enabled: true },
    ])
  })

  it('the edit dialog sends the values it opened with; a refusal shows the current values and keeps the dialog open', async () => {
    const body = view('default')
    const refusal = fixture('watchlist_refusal', 'changed_since_opened')
    const current = refusal.current as WatchlistEntryView
    const entry = body.entries.find((e) => e.entry_id === current.entry_id) as WatchlistEntryView
    const answers = [json(refusal, 409), json(fixture('watchlist_changed', 'edit_saved'))]
    const { fetch } = await show(body, {
      [`PUT /watchlist/entries/${entry.entry_id}`]: (url, init) => (answers.shift() as typeof answers[0])(url, init),
    })
    fireEvent.click(within(rowOf(entry)).getByRole('button', { name: WORDS.editTitle(entry.name) }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.editTitleModal })
    const common = within(dialog).getByLabelText(WORDS.commonName) as HTMLInputElement
    expect(common.value).toBe(entry.common_name)
    expect(within(dialog).getByLabelText(WORDS.scientificName)).toBeDisabled()
    fireEvent.change(common, { target: { value: 'SENTINEL common' } })
    fireEvent.change(within(dialog).getByLabelText(WORDS.alertThreshold), { target: { value: '40' } })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.save }))

    await within(dialog).findByText(refusal.detail)
    const opened = {
      common_name: entry.common_name, threat_level: entry.threat_level, bsl_level: entry.bsl_level,
      alert_threshold: entry.alert_threshold, notes: entry.notes, organism_type: entry.organism_type,
      annotation: entry.annotation, enabled: entry.enabled,
    }
    const sent = requests(fetch, `PUT /watchlist/entries/${entry.entry_id}`)
    expect(sent[0].body).toEqual({
      fields: { ...opened, common_name: 'SENTINEL common', alert_threshold: 40 },
      opened,
    })
    // Refused: the dialog stays open and shows the values the watchlist holds now.
    expect(screen.getByRole('dialog', { name: WORDS.editTitleModal })).toBeInTheDocument()
    expect((within(dialog).getByLabelText(WORDS.commonName) as HTMLInputElement).value).toBe(current.common_name)
    expect((within(dialog).getByLabelText(WORDS.alertThreshold) as HTMLInputElement).value).toBe(String(current.alert_threshold))
    expect((within(dialog).getByLabelText(WORDS.enabled) as HTMLInputElement).checked).toBe(current.enabled)

    // A second Save is checked against the current values.
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.save }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.editTitleModal })).toBeNull())
    expect(requests(fetch, `PUT /watchlist/entries/${entry.entry_id}`)[1].body).toMatchObject({
      opened: {
        common_name: current.common_name, threat_level: current.threat_level, bsl_level: current.bsl_level,
        alert_threshold: current.alert_threshold, enabled: current.enabled,
      },
    })
    await waitFor(() => expect(within(polite()).getByText(fixture('watchlist_changed', 'edit_saved').sentence)).toBeInTheDocument())
  })

  it('a Save closes the dialog only once the page was read again, so the table never shows the old values', async () => {
    const body = view('default')
    const entry = body.entries[1]
    const after = structuredClone(body)
    after.entries[1].common_name = 'SENTINEL saved'
    const reread = held(() => Response.json(after))
    let readsSoFar = 0
    const { fetch } = await show(body, {
      'GET /watchlist': (url, init) => (readsSoFar++ === 0 ? json(body)(url, init) : reread.handler(url, init)),
      [`PUT /watchlist/entries/${entry.entry_id}`]: json(fixture('watchlist_changed', 'edit_saved')),
    })
    fireEvent.click(within(rowOf(entry)).getByRole('button', { name: WORDS.editTitle(entry.name) }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.editTitleModal })
    fireEvent.change(within(dialog).getByLabelText(WORDS.commonName), { target: { value: 'SENTINEL saved' } })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.save }))
    await waitFor(() => expect(requests(fetch, `PUT /watchlist/entries/${entry.entry_id}`)).toHaveLength(1))
    await waitFor(() => expect(reads(fetch).length).toBeGreaterThan(1))
    await act(async () => { await vi.advanceTimersByTimeAsync(50) })
    // The page is being read again: the dialog stays, its fields wait.
    expect(screen.getByRole('dialog', { name: WORDS.editTitleModal })).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: WORDS.save })).toBeDisabled()
    reread.release()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.editTitleModal })).toBeNull())
    expect(within(rowOf(entry)).getByText('(SENTINEL saved)')).toBeInTheDocument()
  })

  it('Remove appears on custom entries only and asks for confirmation', async () => {
    const body = view('default')
    const custom = body.entries.find((e) => e.removable) as WatchlistEntryView
    const builtin = body.entries.find((e) => !e.removable) as WatchlistEntryView
    const removed = fixture('watchlist_changed', 'custom_removed')
    const { fetch } = await show(body, { [`DELETE /watchlist/custom/${custom.entry_id}`]: json(removed) })
    expect(within(rowOf(builtin)).queryByRole('button', { name: WORDS.removeTitle(builtin.name) })).toBeNull()
    const removable = body.entries.filter((e) => e.removable).length
    expect(within(main()).getAllByRole('button', { name: /^Remove / })).toHaveLength(removable)

    fireEvent.click(within(rowOf(custom)).getByRole('button', { name: WORDS.removeTitle(custom.name) }))
    let dialog = await screen.findByRole('dialog', { name: WORDS.removeModalTitle })
    expect(dialog).toHaveTextContent(`${WORDS.removeLead}${custom.name}${WORDS.removeTail}`)
    expect(within(dialog).getByText(WORDS.removeNote)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.removeModalTitle })).toBeNull())
    expect(requests(fetch, `DELETE /watchlist/custom/${custom.entry_id}`)).toHaveLength(0)

    fireEvent.click(within(rowOf(custom)).getByRole('button', { name: WORDS.removeTitle(custom.name) }))
    dialog = await screen.findByRole('dialog', { name: WORDS.removeModalTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.remove }))
    await waitFor(() => expect(within(polite()).getByText(removed.sentence)).toBeInTheDocument())
    expect(requests(fetch, `DELETE /watchlist/custom/${custom.entry_id}`)).toHaveLength(1)
  })

  it('config.changed refetches the page', async () => {
    const body = view('default')
    let current = body
    const { fetch } = await show(body, { 'GET /watchlist': () => Response.json(current) })
    const before = reads(fetch).length
    current = { ...view('default'), stats: { ...body.stats, total: 777 } }
    await emit('config.changed')
    await waitFor(() => expect(reads(fetch).length).toBeGreaterThan(before))
    await within(main()).findByText('777')
    // The run's status does not change the watchlist.
    const after = reads(fetch).length
    await emit('run.status')
    expect(reads(fetch).length).toBe(after)
  })

  it("the Watchlist page's Genome/BLAST column refetches after a genome job", async () => {
    // F14: a genome fetched, imported or deleted changes the Genome/BLAST
    // column. job.done carries no kind, so the page asks GET /jobs which
    // ended job it was: a genome job reads the page again, a lookup does not.
    const body = view('default')
    const entry = body.entries.find((e) => e.genome_label !== null) as WatchlistEntryView
    let current = body
    let jobs: unknown[] = []
    const { fetch } = await show(body, {
      'GET /watchlist': () => Response.json(current),
      'GET /jobs': () => Response.json({ jobs }),
    })
    expect(within(rowOf(entry)).getByText(entry.genome_label as string)).toBeInTheDocument()
    const fetched = { ...view('default'), entries: body.entries.map((e) => (e.entry_id === entry.entry_id
      ? { ...e, genome_label: 'SENTINEL Genome: Downloaded', blast_label: 'SENTINEL BLAST DB: Built' } : e)) }
    current = fetched

    jobs = [{ ...fixture('jobs', 'watchlist_lookup_done'), id: 'l1' }]
    const before = reads(fetch).length
    await emit('job.done')
    await waitFor(() => expect(requests(fetch, 'GET /jobs').length).toBeGreaterThan(1))
    await act(async () => { await vi.advanceTimersByTimeAsync(50) })
    expect(reads(fetch).length).toBe(before)

    jobs = [...jobs, { ...fixture('jobs', 'genome_download_done'), id: 'g1' }]
    await emit('job.done')
    await within(rowOf(entry)).findByText('SENTINEL Genome: Downloaded')
    expect(within(rowOf(entry)).getByText('SENTINEL BLAST DB: Built')).toBeInTheDocument()
    expect(reads(fetch).length).toBe(before + 1)
  })

  it('a 403 offers Reload only when reload is true', async () => {
    const answers = [
      json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, 403),
      json({ detail: 'SENTINEL loopback', code: 'loopback', reload: false }, 403),
    ]
    await show(view('default'), {
      'PUT /watchlist/entries/enabled': (url, init) => (answers.shift() as typeof answers[0])(url, init),
    })
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.enableAll }))
    await within(assertive()).findByText('SENTINEL restart')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      .click(within(assertive()).getByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)

    fireEvent.click(within(main()).getByRole('button', { name: WORDS.enableAll }))
    await within(assertive()).findByText('SENTINEL loopback')
    expect(within(assertive()).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()
  })

  it('a button that sent a request is disabled until the answer', async () => {
    const answer = held(() => Response.json(fixture('watchlist_changed', 'entries_off')))
    await show(view('default'), { 'PUT /watchlist/entries/enabled': answer.handler })
    const enable = within(main()).getByRole('button', { name: WORDS.enableAll })
    fireEvent.click(enable)
    await waitFor(() => expect(enable).toBeDisabled())
    expect(within(main()).getByRole('button', { name: WORDS.disableAll })).toBeDisabled()
    await act(async () => {
      answer.release()
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => expect(enable).toBeEnabled())
  })

  it('the startup notice and the shared-instances note are shown when sent', async () => {
    const notes = view('notes')
    let current = notes
    const { fetch, unmount } = await show(notes, {
      'GET /watchlist': () => Response.json(current),
      'POST /watchlist/startup-note/dismiss': () => {
        current = { ...notes, startup_note: null }
        return Response.json(fixture('watchlist_changed', 'note_dismissed'))
      },
    })
    const startup = within(main()).getByRole('region', { name: OWN_WORDS.startupNote })
    expect(startup).toHaveTextContent(`${WORDS.startupLead}${notes.startup_note}`)
    expect(within(main()).getByText(notes.shared_note as string)).toBeInTheDocument()
    expect(within(main()).getByText(notes.index_missing_sentence as string)).toBeInTheDocument()
    expect(within(main()).getByText(notes.genome_note as string)).toBeInTheDocument()
    expect(within(main()).getByText(notes.invalid_files_sentence as string)).toBeInTheDocument()
    expect(within(main()).getByText(notes.validation_note)).toBeInTheDocument()

    // Dismiss asks the server; the note goes when the page is read again without it.
    fireEvent.click(within(startup).getByRole('button', { name: WORDS.dismiss }))
    await waitFor(() => expect(within(main()).queryByRole('region', { name: OWN_WORDS.startupNote })).toBeNull())
    expect(requests(fetch, 'POST /watchlist/startup-note/dismiss')).toHaveLength(1)
    unmount()

    await show(view('default'))
    expect(within(main()).queryByRole('region', { name: OWN_WORDS.startupNote })).toBeNull()
    expect(within(main()).queryByText(notes.shared_note as string)).toBeNull()
  })

  it('has no axe violations, with its notes and with the edit dialog open', async () => {
    const body = view('notes')
    await show(body)
    expect(await axeViolations(main())).toEqual([])
    fireEvent.click(within(rowOf(body.entries[0])).getByRole('button', { name: WORDS.editTitle(body.entries[0].name) }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.editTitleModal })
    expect(await axeViolations(dialog)).toEqual([])
  })

  it('the edit dialog returns the focus to its Edit button after Cancel and after Save', async () => {
    const body = view('default')
    const entry = body.entries[1]
    await show(body, { [`PUT /watchlist/entries/${entry.entry_id}`]: json(fixture('watchlist_changed', 'edit_saved')) })
    const edit = () => within(rowOf(entry)).getByRole('button', { name: WORDS.editTitle(entry.name) })
    edit().focus()
    fireEvent.click(edit())
    let dialog = await screen.findByRole('dialog', { name: WORDS.editTitleModal })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.editTitleModal })).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(edit()))

    fireEvent.click(edit())
    dialog = await screen.findByRole('dialog', { name: WORDS.editTitleModal })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.save }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.editTitleModal })).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(edit()))
  })

  it('the Remove dialog returns the focus to Remove after Cancel, and to the table heading after a removal', async () => {
    const body = view('default')
    const custom = body.entries.find((e) => e.removable) as WatchlistEntryView
    const after = { ...view('default'), entries: body.entries.filter((e) => e.entry_id !== custom.entry_id) }
    let current = body
    await show(body, {
      'GET /watchlist': () => Response.json(current),
      [`DELETE /watchlist/custom/${custom.entry_id}`]: () => {
        current = after
        return Response.json(fixture('watchlist_changed', 'custom_removed'))
      },
    })
    const remove = () => within(rowOf(custom)).getByRole('button', { name: WORDS.removeTitle(custom.name) })
    fireEvent.click(remove())
    let dialog = await screen.findByRole('dialog', { name: WORDS.removeModalTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(document.activeElement).toBe(remove()))

    fireEvent.click(remove())
    dialog = await screen.findByRole('dialog', { name: WORDS.removeModalTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.remove }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.removeModalTitle })).toBeNull())
    // The row is gone: the focus goes to the table's heading.
    await waitFor(() => expect(document.activeElement).toBe(within(main()).getByRole('heading', { level: 2, name: WORDS.tableTitle })))
  })

  it('the page stays drawn across a page or search change: the focus stays, and a notice survives', async () => {
    const first = view('default')
    const second = { ...view('second_page'), pages: 3, query: { ...view('second_page').query } }
    const changed = fixture('watchlist_changed', 'entries_off')
    const pageTwo = held(() => Response.json(second))
    const { fetch } = await show(first, {
      'GET /watchlist': (url, init) => (url.searchParams.get('page') === '2' ? pageTwo.handler(url, init) : Response.json(first)),
      'PUT /watchlist/entries/enabled': json(changed),
    })
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.enableAll }))
    await waitFor(() => expect(within(polite()).getByText(changed.sentence)).toBeInTheDocument())

    const next = within(main()).getByRole('button', { name: PAGER_WORDS.nextPage })
    next.focus()
    fireEvent.click(next)
    // While the next page is asked for, the page shown stays drawn, with its notice.
    await waitFor(() => expect(reads(fetch).at(-1)?.url.searchParams.get('page')).toBe('2'))
    expect(within(main()).getByRole('group', { name: OWN_WORDS.stats })).toBeInTheDocument()
    expect(within(polite()).getByText(changed.sentence)).toBeInTheDocument()
    await act(async () => {
      pageTwo.release()
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => expect(within(main()).getByText(PAGER_WORDS.pageOf(2, 3))).toBeInTheDocument())
    expect(document.activeElement).toBe(next)
    expect(within(polite()).getByText(changed.sentence)).toBeInTheDocument()

    const search = within(main()).getByRole('searchbox', { name: OWN_WORDS.search })
    search.focus()
    fireEvent.change(search, { target: { value: 'anthracis' } })
    fireEvent.submit(search.closest('form') as HTMLFormElement)
    await waitFor(() => expect(reads(fetch).at(-1)?.url.searchParams.get('q')).toBe('anthracis'))
    await waitFor(() => expect(within(main()).getByText(PAGER_WORDS.pageOf(1, 2))).toBeInTheDocument())
    expect(document.activeElement).toBe(search)
  })

  it('a watchlist that cannot be read states why', async () => {
    serve(shell({ 'GET /watchlist': json(view('error')) }))
    await renderApp({ url: '/watchlist' })
    expect(await within(main()).findByText(view('error').message as string)).toBeInTheDocument()
    expect(within(main()).queryByRole('table')).toBeNull()
  })
})
