import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView, WatchlistLookupResponse } from '../api/client'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { emitEvent, jobAs, showWatchlist, watchlistMain as main, watchlistView as view } from '../test/watchlist'
import { OWN_WORDS, WORDS } from './words'

const lookupPolite = () => screen.getByRole('status', { name: OWN_WORDS.lookupNotices })
const lookupAlert = () => screen.getByRole('alert', { name: OWN_WORDS.lookupNotices })
const addPolite = () => screen.getByRole('status', { name: OWN_WORDS.addNotices })
const addAlert = () => screen.getByRole('alert', { name: OWN_WORDS.addNotices })
const found = (): WatchlistLookupResponse => structuredClone(fixture('watchlist_lookup', 'found'))
const started = (id: string) => ({ job: { ...fixture('watchlist_job_started', 'lookup').job, id } })

/** The Add Custom Species section, opened. */
function openAdd() {
  const toggle = within(main()).getByRole('button', { name: new RegExp(`^${WORDS.addTitle}`) })
  expect(toggle).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(toggle)
  expect(toggle).toHaveAttribute('aria-expanded', 'true')
  return within(main()).getByRole('region', { name: new RegExp(`^${WORDS.addTitle}`) })
}

const field = (section: HTMLElement, label: string) => within(section).getByLabelText(label) as HTMLInputElement
const type = (input: HTMLInputElement | HTMLSelectElement, value: string) => fireEvent.change(input, { target: { value } })

describe('Add Custom Species', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('holds Dash\'s fields with their help and defaults', async () => {
    await showWatchlist(view('default'))
    const section = openAdd()
    expect(field(section, WORDS.speciesName)).toHaveAttribute('placeholder', WORDS.speciesPlaceholder)
    expect(field(section, WORDS.taxonomyId)).toHaveAttribute('placeholder', WORDS.taxonomyIdPlaceholder)
    expect(field(section, WORDS.dbTaxidLabel)).toHaveAttribute('placeholder', WORDS.optional)
    expect(field(section, WORDS.threatLevel).value).toBe('moderate')
    expect(field(section, WORDS.threshold).value).toBe('10')
    expect(field(section, WORDS.organismType).value).toBe('')
    expect(field(section, WORDS.annotation)).toHaveAttribute('placeholder', WORDS.annotationPlaceholder)
    expect(within(section).getByText(WORDS.taxonomyIdTitle)).toBeInTheDocument()
    expect(within(section).getByText(WORDS.dbTaxidTitle)).toBeInTheDocument()
    expect(within(section).getByText(WORDS.addAnnotationTitle)).toBeInTheDocument()
    // Nothing can be looked up or added without a name.
    expect(within(section).getByRole('button', { name: WORDS.lookup })).toBeDisabled()
    expect(within(section).getByRole('button', { name: WORDS.add })).toBeDisabled()
  })

  it('Look up follows the job and Use This fills the form', async () => {
    let job: JobView = { ...jobAs('watchlist_lookup_done', 'lk1'), state: 'running', ended_at: null, outcome_text: null }
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/lookup': json(started('lk1'), 202),
      'GET /jobs/lk1': () => Response.json(job),
      'GET /watchlist/lookups/lk1': json({ ...found(), job_id: 'lk1' }),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), 'Francisella tularensis')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/lookup').map((r) => r.body))
      .toEqual([{ name: 'Francisella tularensis', databases: ['ncbi', 'gtdb'] }]))
    await waitFor(() => expect(within(lookupPolite()).getByText(job.progress_text as string)).toBeInTheDocument())
    expect(within(section).getByRole('button', { name: WORDS.lookup })).toBeDisabled()
    // The candidates are read only once the job has ended.
    expect(requests(fetch, 'GET /watchlist/lookups/lk1')).toHaveLength(0)

    job = jobAs('watchlist_lookup_done', 'lk1')
    await emitEvent('job.done')
    const result = found()
    await waitFor(() => expect(within(lookupPolite()).getByText(result.sentence)).toBeInTheDocument())
    const ncbi = within(section).getByRole('group', { name: WORDS.ncbi })
    expect(ncbi.textContent).toContain('Francisella tularensis')
    expect(ncbi.textContent).toContain(WORDS.lookupTaxid(263))
    expect(ncbi.textContent).toContain(`${WORDS.lookupCommonName}tularemia`)
    expect(ncbi.textContent).toContain(`${WORDS.lookupRank}species`)
    const gtdb = within(section).getByRole('group', { name: WORDS.gtdb })
    expect(gtdb.textContent).toContain('s__Francisella tularensis')
    expect(gtdb.textContent).toContain(`${WORDS.lookupTaxonomy}${result.lookup?.gtdb?.gtdb_taxonomy}`)

    fireEvent.click(within(gtdb).getByRole('button', { name: WORDS.useThis }))
    expect(field(section, WORDS.speciesName).value).toBe('s__Francisella tularensis')
    expect(field(section, WORDS.taxonomyId).value).toBe('')
    fireEvent.click(within(ncbi).getByRole('button', { name: WORDS.useThis }))
    expect(field(section, WORDS.speciesName).value).toBe('Francisella tularensis')
    expect(field(section, WORDS.taxonomyId).value).toBe('263')
  })

  it('Add sends the form and states the outcome', async () => {
    const added = { sentence: 'Added Francisella tularensis to the watchlist.', version: 'f1x7u4e0-9' }
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/lookup': json(started('lk2'), 202),
      'GET /jobs/lk2': json(jobAs('watchlist_lookup_done', 'lk2')),
      'GET /watchlist/lookups/lk2': json({ ...found(), job_id: 'lk2' }),
      'POST /watchlist/custom': json(added),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), 'Francisella tularensis')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    const ncbi = await within(section).findByRole('group', { name: WORDS.ncbi })
    fireEvent.click(within(ncbi).getByRole('button', { name: WORDS.useThis }))
    type(field(section, WORDS.dbTaxidLabel), '4000263')
    type(field(section, WORDS.threatLevel), 'critical')
    type(field(section, WORDS.threshold), '5')
    type(field(section, WORDS.organismType), 'bacteria')
    type(field(section, WORDS.annotation), 'Type A and B')
    const reads = requests(fetch, 'GET /watchlist').length
    fireEvent.click(within(section).getByRole('button', { name: WORDS.add }))
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/custom')).toHaveLength(1))
    expect(requests(fetch, 'POST /watchlist/custom')[0].body).toEqual({
      name: 'Francisella tularensis', taxid: 263, db_taxid: 4000263, threat_level: 'critical', alert_threshold: 5,
      organism_type: 'bacteria', annotation: 'Type A and B', lookup: found().lookup,
    })
    await waitFor(() => expect(within(addPolite()).getByText(added.sentence)).toBeInTheDocument())
    // The form is emptied as Dash empties it, and the lookup's result is gone.
    expect(field(section, WORDS.speciesName).value).toBe('')
    expect(field(section, WORDS.taxonomyId).value).toBe('')
    expect(field(section, WORDS.threatLevel).value).toBe('moderate')
    expect(field(section, WORDS.threshold).value).toBe('10')
    expect(within(section).queryByRole('group', { name: WORDS.ncbi })).toBeNull()
    await waitFor(() => expect(requests(fetch, 'GET /watchlist').length).toBeGreaterThan(reads))
  })

  it('an Add without Use This sends no lookup; an empty threshold is 10, a text is sent as typed', async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/custom': json(fixture('watchlist_refusal', 'invalid'), 409),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), ' Examplea nova ')
    type(field(section, WORDS.taxonomyId), 'abc')
    type(field(section, WORDS.threshold), '')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.add }))
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/custom')).toHaveLength(1))
    expect(requests(fetch, 'POST /watchlist/custom')[0].body).toEqual({
      name: ' Examplea nova ', taxid: 'abc', db_taxid: null, threat_level: 'moderate', alert_threshold: 10,
      organism_type: null, annotation: '', lookup: null,
    })
    const refusal = fixture('watchlist_refusal', 'invalid')
    await waitFor(() => expect(within(addAlert()).getByText(refusal.detail)).toBeInTheDocument())
    // A refusal keeps what was typed.
    expect(field(section, WORDS.speciesName).value).toBe(' Examplea nova ')
    expect(field(section, WORDS.taxonomyId).value).toBe('abc')
  })

  it('a name changed after Use This sends no lookup', async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/lookup': json(started('lk5'), 202),
      'GET /jobs/lk5': json(jobAs('watchlist_lookup_done', 'lk5')),
      'GET /watchlist/lookups/lk5': json({ ...found(), job_id: 'lk5' }),
      'POST /watchlist/custom': json({ sentence: 'Added.', version: 'v' }),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), 'Francisella tularensis')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    const ncbi = await within(section).findByRole('group', { name: WORDS.ncbi })
    fireEvent.click(within(ncbi).getByRole('button', { name: WORDS.useThis }))
    type(field(section, WORDS.speciesName), 'Francisella novicida')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.add }))
    await waitFor(() => expect(requests(fetch, 'POST /watchlist/custom')).toHaveLength(1))
    expect(requests(fetch, 'POST /watchlist/custom')[0].body).toMatchObject({ name: 'Francisella novicida', taxid: 263, lookup: null })
  })

  it('a lookup that finds nothing, or that no database was chosen for, says so', async () => {
    const notFound = fixture('watchlist_lookup', 'not_found_offline')
    let databasesSent: unknown = null
    await showWatchlist(view('default'), {
      'POST /watchlist/lookup': (_url, init) => {
        databasesSent = (JSON.parse(String(init.body)) as { databases: unknown }).databases
        return (databasesSent as string[]).length === 0
          ? Response.json(fixture('watchlist_job_refusal', 'no_databases'), { status: 409 })
          : Response.json(started('lk3'), { status: 202 })
      },
      'GET /jobs/lk3': json(jobAs('watchlist_lookup_done', 'lk3')),
      'GET /watchlist/lookups/lk3': json({ ...notFound, job_id: 'lk3' }),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), 'Francisella tularensis')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    await waitFor(() => expect(within(lookupPolite()).getByText(notFound.sentence)).toBeInTheDocument())
    expect(within(section).queryByRole('button', { name: WORDS.useThis })).toBeNull()

    const databases = within(main()).getByRole('group', { name: OWN_WORDS.databasesGroup })
    fireEvent.click(within(databases).getByRole('checkbox', { name: WORDS.ncbi }))
    fireEvent.click(within(databases).getByRole('checkbox', { name: WORDS.gtdb }))
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    const refusal = fixture('watchlist_job_refusal', 'no_databases')
    await waitFor(() => expect(within(lookupAlert()).getByText(refusal.detail)).toBeInTheDocument())
    expect(databasesSent).toEqual([])
  })

  it('has no axe violations with a lookup shown', async () => {
    await showWatchlist(view('default'), {
      'POST /watchlist/lookup': json(started('lk4'), 202),
      'GET /jobs/lk4': json(jobAs('watchlist_lookup_done', 'lk4')),
      'GET /watchlist/lookups/lk4': json({ ...found(), job_id: 'lk4' }),
    })
    const section = openAdd()
    type(field(section, WORDS.speciesName), 'Francisella tularensis')
    fireEvent.click(within(section).getByRole('button', { name: WORDS.lookup }))
    await within(section).findByRole('group', { name: WORDS.ncbi })
    expect(await axeViolations(section)).toEqual([])
  })
})
