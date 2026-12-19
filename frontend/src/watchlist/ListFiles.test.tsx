import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { WATCHLIST_DOWNLOAD_URL, type WatchlistListEntriesResponse } from '../api/client'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { emitEvent, showWatchlist, watchlistMain as main, watchlistView as view } from '../test/watchlist'
import { OWN_WORDS, WORDS } from './words'

const entries = (name: string): WatchlistListEntriesResponse => structuredClone(fixture('watchlist_entries', name))
const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })

/** The Watchlist Files section, opened. */
async function openFiles() {
  const toggle = within(main()).getByRole('button', { name: WORDS.filesTitle })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  return within(main()).getByRole('region', { name: WORDS.filesTitle })
}

/** The item of one list in the files section. */
function itemOf(files: HTMLElement, listId: string): HTMLElement {
  const item = files.querySelector<HTMLElement>(`[data-list-id="${listId}"]`)
  if (item === null) throw new Error(`no item for ${listId}`)
  return item
}

describe('Watchlist Files', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('lists the built-in and the custom lists with their state, source and count', async () => {
    const body = view('default')
    await showWatchlist(body)
    const files = await openFiles()
    const builtin = within(files).getByRole('list', { name: WORDS.builtIn })
    const custom = within(files).getByRole('list', { name: WORDS.custom })
    expect(within(builtin).getAllByRole('listitem').map((li) => li.dataset.listId)).toEqual(['clinical_pathogens', 'foodborne'])
    expect(within(custom).getAllByRole('listitem').map((li) => li.dataset.listId)).toEqual(['imported_survey', 'field_agents'])
    const clinical = itemOf(files, 'clinical_pathogens')
    expect(within(clinical).getByText(WORDS.listActive)).toBeInTheDocument()
    expect(within(clinical).getByText('Builtin')).toBeInTheDocument()
    expect(within(clinical).getByText(WORDS.pathogens(3))).toBeInTheDocument()
    expect(within(clinical).getByText('Common clinical pathogens')).toBeInTheDocument()
    expect(within(itemOf(files, 'foodborne')).getByText(WORDS.listOff)).toBeInTheDocument()
    expect(within(itemOf(files, 'imported_survey')).getByText(WORDS.pathogens(28))).toBeInTheDocument()
  })

  it('a list expands to its entries on open and drops them on close', async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'GET /watchlist/lists/clinical_pathogens/entries': json(entries('list_on')),
    })
    const files = await openFiles()
    const entriesRead = () => requests(fetch, 'GET /watchlist/lists/clinical_pathogens/entries')
    // Nothing is read for a list that is not open.
    expect(entriesRead()).toHaveLength(0)
    const clinical = itemOf(files, 'clinical_pathogens')
    const expand = within(clinical).getByRole('button', { name: /Clinical Pathogens/ })
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(expand)
    expect(expand).toHaveAttribute('aria-expanded', 'true')
    const opened = await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    expect(entriesRead()).toHaveLength(1)
    const table = within(opened).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent))
      .toEqual([WORDS.enabled, WORDS.nestedName, WORDS.nestedThreat, WORDS.threshold])
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows.map((r) => within(r).getAllByRole('cell')[1].textContent))
      .toEqual(['Francisella tularensis', 'Bacillus anthracis', 'Escherichia coli'])
    expect(within(rows[2]).getByText('Moderate')).toBeInTheDocument()
    expect(within(rows[2]).getByText('50')).toBeInTheDocument()
    expect(within(rows[2]).getByRole('switch', { name: OWN_WORDS.screen('Escherichia coli') })).not.toBeChecked()

    fireEvent.click(expand)
    expect(expand).toHaveAttribute('aria-expanded', 'false')
    expect(within(clinical).queryByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })).toBeNull()
    expect(within(clinical).queryByText('Escherichia coli')).toBeNull()
  })

  it("an opened list whose refetch fails keeps its entries and marks them not current", async () => {
    let read = 0
    await showWatchlist(view('default'), {
      'GET /watchlist/lists/clinical_pathogens/entries': (url, init) => (read++ === 0
        ? json(entries('list_on'))(url, init)
        : new Response('{"detail": "down"}', { status: 500, headers: { 'Content-Type': 'application/json' } })),
    })
    const files = await openFiles()
    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    const opened = await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    await within(opened).findByText('Francisella tularensis')
    expect(opened.querySelector('[data-stale-mark]')).toBeNull()
    await emitEvent('config.changed')
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    await waitFor(() => expect(opened.querySelector('[data-stale-mark]')).not.toBeNull())
    expect(within(opened).getByText('Francisella tularensis')).toBeInTheDocument()
    expect(read).toBeGreaterThan(1)
  })

  it('an opened list draws 25 entries until Show all', async () => {
    const many = entries('list_on')
    const template = many.entries[0]
    many.entries = Array.from({ length: 129 }, (_, i) => ({
      ...template, entry_id: `id${i}`, name: `Organism ${String(i).padStart(3, '0')}`,
    }))
    await showWatchlist(view('default'), { 'GET /watchlist/lists/clinical_pathogens/entries': json(many) })
    const files = await openFiles()
    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    const opened = await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    expect(within(opened).getAllByRole('row')).toHaveLength(25 + 1)
    fireEvent.click(within(opened).getByRole('button', { name: WORDS.showAll(129) }))
    expect(within(opened).getAllByRole('row')).toHaveLength(129 + 1)
  })

  it("a list's switch and an opened entry's switch send the wanted state", async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'GET /watchlist/lists/clinical_pathogens/entries': json(entries('list_on')),
      'PUT /watchlist/lists/clinical_pathogens': json(fixture('watchlist_changed', 'list_on')),
      'PUT /watchlist/lists/foodborne': json(fixture('watchlist_changed', 'list_on')),
      'PUT /watchlist/entries/enabled': json(fixture('watchlist_changed', 'entries_off')),
    })
    const files = await openFiles()
    fireEvent.click(within(itemOf(files, 'foodborne')).getByRole('switch', { name: OWN_WORDS.screenList('Foodborne') }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/lists/foodborne').map((r) => r.body)).toEqual([{ enabled: true }]))
    await waitFor(() => expect(within(itemOf(files, 'clinical_pathogens'))
      .getByRole('switch', { name: OWN_WORDS.screenList('Clinical Pathogens') })).not.toBeDisabled())
    fireEvent.click(within(itemOf(files, 'clinical_pathogens')).getByRole('switch', { name: OWN_WORDS.screenList('Clinical Pathogens') }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/lists/clinical_pathogens').map((r) => r.body)).toEqual([{ enabled: false }]))

    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    const opened = await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    await waitFor(() => expect(within(opened).getByRole('switch', { name: OWN_WORDS.screen('Escherichia coli') })).not.toBeDisabled())
    fireEvent.click(within(opened).getByRole('switch', { name: OWN_WORDS.screen('Escherichia coli') }))
    await waitFor(() => expect(requests(fetch, 'PUT /watchlist/entries/enabled').map((r) => r.body))
      .toEqual([{ entry_ids: ['9adaae18cc3fa11060d0'], enabled: true }]))
    await waitFor(() => expect(within(polite()).getByText(fixture('watchlist_changed', 'entries_off').sentence)).toBeInTheDocument())
  })

  it('an entry of a list that is switched off has no switch it could use, and an unreadable list says why', async () => {
    await showWatchlist(view('default'), {
      'GET /watchlist/lists/foodborne/entries': json(entries('list_off')),
      'GET /watchlist/lists/clinical_pathogens/entries': json(entries('error')),
    })
    const files = await openFiles()
    const food = itemOf(files, 'foodborne')
    fireEvent.click(within(food).getByRole('button', { name: /Foodborne/ }))
    const opened = await within(food).findByRole('region', { name: OWN_WORDS.listEntries('Foodborne') })
    expect(within(opened).getByRole('switch', { name: OWN_WORDS.screen('Listeria monocytogenes') })).toBeDisabled()
    // Its switches take no focus, so the region itself is a tab stop: a
    // keyboard can still scroll it (axe scrollable-region-focusable).
    expect(opened).toHaveAttribute('tabindex', '0')
    opened.focus()
    expect(opened).toHaveFocus()
    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    expect(await within(clinical).findByText(entries('error').message as string)).toBeInTheDocument()
  })

  it('config.changed reads an opened list again', async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'GET /watchlist/lists/clinical_pathogens/entries': json(entries('list_on')),
    })
    const files = await openFiles()
    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    expect(requests(fetch, 'GET /watchlist/lists/clinical_pathogens/entries')).toHaveLength(1)
    await emitEvent('config.changed')
    await waitFor(() => expect(requests(fetch, 'GET /watchlist/lists/clinical_pathogens/entries')).toHaveLength(2))
  })

  it('a custom list can be deleted after confirmation; a built-in list offers no delete', async () => {
    const changed = { sentence: 'Removed: Imported survey', version: 'f1x7u4e0-5' }
    const { fetch } = await showWatchlist(view('default'), {
      'DELETE /watchlist/lists/imported_survey': json(changed),
    })
    const files = await openFiles()
    const remove = (id: string, name: string) =>
      within(itemOf(files, id)).queryByRole('button', { name: OWN_WORDS.removeList(name) })
    expect(remove('clinical_pathogens', 'Clinical Pathogens')).toBeNull()
    expect(remove('foodborne', 'Foodborne')).toBeNull()
    // A list of the project's own folder is not the operator's import: no delete.
    expect(remove('field_agents', 'Field agents')).toBeNull()
    const button = remove('imported_survey', 'Imported survey') as HTMLElement
    expect(button).toHaveAttribute('title', WORDS.removeListTitle)

    button.focus()
    fireEvent.click(button)
    let dialog = await screen.findByRole('dialog', { name: WORDS.removeListTitle })
    expect(dialog.textContent).toContain(`${OWN_WORDS.removeListLead}Imported survey${OWN_WORDS.removeListTail}`)
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(requests(fetch, 'DELETE /watchlist/lists/imported_survey')).toHaveLength(0)
    await waitFor(() => expect(document.activeElement).toBe(button))

    fireEvent.click(button)
    dialog = await screen.findByRole('dialog', { name: WORDS.removeListTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.remove }))
    await waitFor(() => expect(requests(fetch, 'DELETE /watchlist/lists/imported_survey')).toHaveLength(1))
    await waitFor(() => expect(within(polite()).getByText(changed.sentence)).toBeInTheDocument())
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('a refused deletion states why', async () => {
    const refusal = fixture('watchlist_refusal', 'builtin_list')
    await showWatchlist(view('default'), {
      'DELETE /watchlist/lists/imported_survey': json(refusal, 409),
    })
    const files = await openFiles()
    fireEvent.click(within(itemOf(files, 'imported_survey')).getByRole('button', { name: OWN_WORDS.removeList('Imported survey') }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.removeListTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.remove }))
    const alert = screen.getByRole('alert', { name: OWN_WORDS.notices })
    await waitFor(() => expect(within(alert).getByText(refusal.detail)).toBeInTheDocument())
  })

  it('Download as YAML is a link to /api/v1/watchlist/download.yaml', async () => {
    await showWatchlist(view('default'))
    const files = await openFiles()
    const link = within(files).getByRole('link', { name: WORDS.downloadYaml })
    expect(WATCHLIST_DOWNLOAD_URL).toBe('/api/v1/watchlist/download.yaml')
    expect(link).toHaveAttribute('href', '/api/v1/watchlist/download.yaml')
    expect(link).toHaveAttribute('download')
  })

  it('the help states the file format with its example', async () => {
    await showWatchlist(view('default'))
    const files = await openFiles()
    const help = within(files).getByText(WORDS.helpSummary).closest('details') as HTMLElement
    expect(help.textContent).toContain(WORDS.helpUploaded)
    const example = help.querySelector('pre') as HTMLElement
    expect(example.textContent).toContain('version: "2.0"\ntaxonomy_support: ["ncbi", "gtdb"]\nmetadata:')
    expect(example.textContent?.split('\n')).toHaveLength(15)
  })

  it('has no axe violations with a list opened', async () => {
    await showWatchlist(view('default'), {
      'GET /watchlist/lists/clinical_pathogens/entries': json(entries('list_on')),
    })
    const files = await openFiles()
    const clinical = itemOf(files, 'clinical_pathogens')
    fireEvent.click(within(clinical).getByRole('button', { name: /Clinical Pathogens/ }))
    await within(clinical).findByRole('region', { name: OWN_WORDS.listEntries('Clinical Pathogens') })
    expect(await axeViolations(files)).toEqual([])
  })
})
