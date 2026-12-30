import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView, OnDemandResult, OnDemandView } from '../api/client'
import { keys, VALIDATION_OFFER_RECHECK_MS } from '../api/queries'
import { COALESCE_MS } from '../api/refresh'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { held, json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const OFFER = 'GET /validation/on-demand'
const ORGANISM = 'Francisella tularensis'
const JOB = 'validation-1'
const one = fixture('organisms', 'one_sample')
const watched = one.view.watched[0]
const unwatched = one.view.rows.find((r) => r.can_validate && !r.watched)!
const POST = `POST /organisms/${watched.counted_taxid}/validate`
const RESULT = `GET /validation/on-demand/jobs/${JOB}`

const job = (name: string, id = JOB): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
const started = { job: { ...fixture('on_demand_job_started', 'default').job, id: JOB } }
const result = (name: string): OnDemandResult => structuredClone(fixture('on_demand_result', name))

/** The server: the sample's organisms, the offer, the jobs and what a validation answers; `now` is changed by a test. */
function server(extra: Routes = {}) {
  const now = {
    offer: fixture('on_demand', 'available') as OnDemandView,
    job: job('on_demand_running'),
    jobs: [] as JobView[],
    result: result('confirmed'),
  }
  const fetch = serve({
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    'GET /samples/barcode03/organisms': json(one),
    'GET /organisms': json(fixture('organisms', 'all_samples')),
    'GET /validation': json(fixture('validation', 'populated')),
    'GET /samples/barcode01/validation': json(fixture('validation', 'one_sample')),
    'GET /samples/barcode03/validation': json(fixture('validation', 'one_sample')),
    'GET /jobs': () => Response.json({ jobs: now.jobs }),
    [`GET /jobs/${JOB}`]: () => Response.json(now.job),
    [OFFER]: () => Response.json(now.offer),
    [POST]: json(started, 202),
    [RESULT]: () => Response.json(now.result),
    ...extra,
  })
  return { now, fetch }
}

const main = () => screen.getByRole('main')
const card = (name: string) => within(main()).getByRole('listitem', { name })
const validate = (name: string) => within(card(name)).queryByRole('button', { name: WORDS.validate })
const dialog = () => screen.findByRole('dialog', { name: WORDS.validateTitle })
const inDialog = (name: string | RegExp) => within(screen.getByRole('dialog')).queryByRole('button', { name })
const polite = () => screen.getByRole('status', { name: WORDS.validateNotices })
const assertive = () => screen.getByRole('alert', { name: WORDS.validateNotices })

async function organisms(url = '/organisms?sample=barcode03') {
  const shown = await renderApp({ url })
  await within(main()).findByRole('listitem', { name: ORGANISM })
  return shown
}

async function open(name = ORGANISM) {
  await userEvent.click(validate(name)!)
  const opened = await dialog()
  await waitFor(() => expect(opened.querySelector('[data-offer="reading"]')).toBeNull())
  return opened
}

async function start() {
  await userEvent.click(inDialog(WORDS.validateStart)!)
  await within(await dialog()).findByRole('button', { name: WORDS.validateCancel })
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

/** The job's record changed and its event arrived. */
async function ends(now: ReturnType<typeof server>['now'], name: string) {
  now.job = job(name)
  await emit('job.done')
}

describe('On-demand validation', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('says when the settings have changed since the run, beside a validation that can start', async () => {
    const { now } = server()
    now.offer = fixture('on_demand', 'settings_changed')
    expect(now.offer.note).toContain('80 (now 90)')
    await organisms()
    const opened = await open()
    expect(within(opened).getByText(now.offer.note!)).toBeVisible()
    expect(within(opened).getByText(WORDS.validateReady)).toBeVisible()
    expect(inDialog(WORDS.validateStart)).toBeEnabled()
    await start()
    expect(within(opened).queryByText(now.offer.note!)).toBeNull()
  })

  it('Validate is drawn where the row says it can be', async () => {
    server()
    await organisms()
    expect(validate(ORGANISM)).toHaveAccessibleDescription(ORGANISM)
    expect(validate(unwatched.name)).toHaveAccessibleDescription(unwatched.name)
    // Detected with fewer reads than the configured minimum.
    const few = one.view.watched.find((w) => w.detected && !w.can_validate)!
    expect(validate(few.name)).toBeNull()
    for (const item of within(main()).getAllByRole('listitem')) {
      const name = within(item).queryByRole('heading')?.textContent
      const row = [...one.view.watched, ...one.view.rows].find((r) => r.name === name)
      if (row === undefined) continue
      expect(within(item).queryAllByRole('button', { name: WORDS.validate }), row.name).toHaveLength(row.can_validate ? 1 : 0)
    }
    // Nothing else is mounted until one is pressed.
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('an unavailable validation keeps the button and states the reason in the dialog', async () => {
    const { now, fetch } = server()
    now.offer = fixture('on_demand', 'no_pipeline')
    await organisms()
    const opened = await open()
    expect(opened).toHaveTextContent(now.offer.reason!)
    expect(opened).not.toHaveTextContent(WORDS.validateReady)
    expect(inDialog(WORDS.validateStart)).toBeDisabled()
    await userEvent.click(inDialog(WORDS.validateClose)!)
    expect(validate(ORGANISM)).toBeEnabled()
    expect(requests(fetch, POST)).toHaveLength(0)
  })

  it('states what it could not read, and reads it again', async () => {
    let broken = true
    const { now } = server({ [OFFER]: () => (broken ? Response.json({}, { status: 500 }) : Response.json(now.offer)) })
    await organisms()
    await userEvent.click(validate(ORGANISM)!)
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    expect(await dialog()).toHaveTextContent(OWN_WORDS.validateOfferError)
    expect(inDialog(WORDS.validateStart)).toBeDisabled()
    broken = false
    await userEvent.click(inDialog(OWN_WORDS.validateTryAgain)!)
    await waitFor(() => expect(inDialog(WORDS.validateStart)).toBeEnabled())
  })

  it('the dialog sends the method and the sample in view', async () => {
    const { fetch } = server()
    await organisms()
    const opened = await open()
    expect(within(opened).getByRole('heading', { name: ORGANISM })).toBeInTheDocument()
    expect(opened).toHaveTextContent(WORDS.validateTaxid(watched.counted_taxid!))
    expect(opened).toHaveTextContent(WORDS.validateReads('310'))
    expect(opened).toHaveTextContent(WORDS.validateSample('barcode03'))
    expect(opened).toHaveTextContent(WORDS.validateReady)
    for (const method of fixture('on_demand', 'available').methods) {
      expect(within(opened).getByRole('radio', { name: method.label })).toHaveAccessibleDescription(method.detail)
    }
    expect(within(opened).getByRole('radio', { name: 'BLAST' })).toBeChecked()
    await userEvent.click(within(opened).getByRole('radio', { name: 'minimap2' }))
    await start()
    // A watched card names its entry: two can be counted under one number (R20).
    expect(requests(fetch, POST).map((r) => r.body)).toEqual([
      { sample: 'barcode03', method: 'minimap2', entry_id: watched.entry_id }])
  })

  it('an unwatched organism is sent by its number, in all samples together', async () => {
    const all = fixture('organisms', 'all_samples').view.rows.find((r) => r.can_validate && !r.watched)!
    const other = `POST /organisms/${all.taxid}/validate`
    const { fetch } = server({ [other]: json(started, 202) })
    await organisms('/organisms')
    const opened = await open(all.name)
    expect(opened).toHaveTextContent(WORDS.validateSample('All Samples'))
    await start()
    expect(requests(fetch, other).map((r) => r.body)).toEqual([{ sample: null, method: 'blast' }])
  })

  it('Close leaves the validation running and says so; Cancel validation asks for a cancel', async () => {
    const cancel = `POST /jobs/${JOB}/cancel`
    const { now, fetch } = server({ [cancel]: json(job('on_demand_running'), 202) })
    await organisms()
    await open()
    await start()
    const opened = await dialog()
    await within(opened).findByText(now.job.progress_text!)
    expect(opened).toHaveTextContent(WORDS.validateRunning(ORGANISM))
    expect(opened).toHaveTextContent(WORDS.validateLeaves)
    expect(inDialog(WORDS.validateStart)).toBeNull()
    expect(within(opened).queryByRole('radio')).toBeNull()

    await userEvent.click(inDialog(WORDS.validateClose)!)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(polite()).toHaveTextContent(WORDS.leftRunning(ORGANISM))
    expect(requests(fetch, cancel)).toHaveLength(0)

    // Any card's Validate shows the one that runs.
    const again = await open(unwatched.name)
    expect(again).toHaveTextContent(WORDS.validateRunning(ORGANISM))
    expect(polite()).not.toHaveTextContent(WORDS.leftRunning(ORGANISM))
    await userEvent.click(inDialog(WORDS.validateCancel)!)
    await waitFor(() => expect(requests(fetch, cancel)).toHaveLength(1))
    expect(await within(again).findByText(WORDS.validateCancelling)).toBeInTheDocument()
    expect(inDialog(WORDS.validateCancel)).toBeDisabled()

    await ends(now, 'on_demand_cancelled')
    expect(await within(again).findByText(now.job.outcome_text!)).toBeInTheDocument()
    expect(inDialog(WORDS.validateStart)).toBeEnabled()
    expect(within(again).queryByRole('link')).toBeNull()
  })

  it('reads whether an analysis can start once the validation holds its folders', async () => {
    // Start is refused while it runs, and the only event is the job's own.
    const { now, fetch } = server()
    const waiting = { ...now.job, state: 'queued' as const, progress_text: null }
    const { job: running } = now
    now.job = waiting
    await organisms()
    await open()
    const read = () => requests(fetch, 'GET /run/status').length
    const before = read()
    await start()
    await emit('job.progress')
    expect(read()).toBe(before)
    now.job = running
    await emit('job.progress')
    await waitFor(() => expect(read()).toBe(before + 1))
    // Not at each step of it.
    now.job = { ...running, progress_text: 'Another step' }
    await emit('job.progress')
    await within(await dialog()).findByText('Another step')
    expect(read()).toBe(before + 1)
  })

  it('a running validation is taken up after a reload and survives a navigation', async () => {
    const { now } = server()
    now.jobs = [job('on_demand_running')]
    now.offer = fixture('on_demand', 'running')
    const { router } = await organisms()
    // The server names the organism: this page did not start it.
    const name = now.offer.running!.organism
    await waitFor(() => expect(polite()).toHaveTextContent(WORDS.leftRunning(name)))
    await act(async () => { await router.navigate({ to: '/validation', search: (prev: object) => prev } as never) })
    expect(polite()).toHaveTextContent(WORDS.leftRunning(name))
    await act(async () => { await router.navigate({ to: '/organisms', search: (prev: object) => prev } as never) })
    await within(main()).findByRole('listitem', { name: ORGANISM })
    const opened = await open()
    expect(opened).toHaveTextContent(WORDS.validateRunning(name))
    expect(opened).toHaveTextContent(now.job.progress_text!)
    expect(inDialog(WORDS.validateCancel)).toBeEnabled()
    // Enter on the opened dialog closes it rather than cancels.
    await waitFor(() => expect(inDialog(WORDS.validateClose)).toHaveFocus())
    // Its end is stated on whichever page is open.
    await userEvent.click(inDialog(WORDS.validateClose)!)
    await act(async () => { await router.navigate({ to: '/qc' } as never) })
    now.jobs = [job('on_demand_done')]
    await ends(now, 'on_demand_done')
    await waitFor(() => expect(polite()).toHaveTextContent(now.result.sentence))
    // Let go, it is not brought back by a list read while it ran.
    await userEvent.click(within(polite()).getByRole('button', { name: RUN_WORDS.dismiss }))
    now.jobs = [job('on_demand_running')]
    await act(async () => { await router.navigate({ to: '/organisms', search: { sample: 'barcode03' } } as never) })
    await within(main()).findByRole('listitem', { name: ORGANISM })
    await emit('job.progress')
    expect(polite()).toBeEmptyDOMElement()
  })

  it('a validation started in another tab is taken up while the page is open', async () => {
    const { now } = server()
    await organisms()
    await open()
    now.jobs = [job('on_demand_running')]
    now.offer = fixture('on_demand', 'running')
    await emit('job.progress')
    expect(await within(await dialog()).findByRole('button', { name: WORDS.validateCancel })).toBeEnabled()
    expect(await dialog()).toHaveTextContent(WORDS.validateRunning(now.offer.running!.organism))
  })

  it('one that another process runs is named, without a Cancel', async () => {
    const jobs = held(() => Response.json({ jobs: [] }))
    const { now } = server({ 'GET /jobs': jobs.handler })
    now.offer = fixture('on_demand', 'running')
    await organisms()
    const opened = await open()
    expect(opened).toHaveTextContent(now.offer.reason!)
    // Not said before the server's jobs were read: it may be one of them.
    expect(opened).not.toHaveTextContent(OWN_WORDS.validateNotHere)
    jobs.release()
    expect(await within(opened).findByText(OWN_WORDS.validateNotHere)).toBeInTheDocument()
    expect(inDialog(WORDS.validateCancel)).toBeNull()
    expect(inDialog(WORDS.validateStart)).toBeDisabled()
  })

  it('the outcome links to the result on the Validation page', async () => {
    const { now } = server()
    const { router } = await organisms('/organisms?sample=barcode03&top=20')
    await open()
    await start()
    await ends(now, 'on_demand_done')
    const opened = await dialog()
    const outcome = await within(opened).findByText(now.result.sentence)
    // Plain, with its check: green is reserved for an earned ALL CLEAR.
    expect(outcome.closest('[data-tone]')).toHaveAttribute('data-tone', 'neutral')
    const link = within(opened).getByRole('link', { name: OWN_WORDS.validateResult })
    const url = new URL(link.getAttribute('href')!, 'http://127.0.0.1')
    expect(url.pathname).toBe('/v2/validation')
    expect(url.searchParams.get('sample')).toBe('barcode01')
    expect(url.searchParams.get('read')).toBe(now.result.result_key)
    await userEvent.click(link)
    await waitFor(() => expect(router.state.location.pathname).toBe('/validation'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(router.state.location.search).toMatchObject({ sample: 'barcode01', read: now.result.result_key })
  })

  it('a minimap2 result is linked to in the Genome Coverage section, a missing one to the page', async () => {
    const { now } = server()
    now.result = result('partial')
    await organisms()
    await open()
    await start()
    await ends(now, 'on_demand_done')
    const opened = await dialog()
    const outcome = await within(opened).findByText(now.result.sentence)
    expect(outcome.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
    const href = within(opened).getByRole('link', { name: OWN_WORDS.validateResult }).getAttribute('href')!
    const search = new URL(href, 'http://127.0.0.1').searchParams
    expect(Object.fromEntries(search)).toEqual({ sample: 'barcode02', tab: 'coverage', coverage: now.result.result_key })
  })

  it('a validation without a result is a caution', async () => {
    const { now } = server()
    now.result = result('no_result')
    await organisms()
    await open()
    await start()
    await ends(now, 'on_demand_no_result')
    const opened = await dialog()
    const outcome = await within(opened).findByText(now.result.sentence)
    expect(outcome.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
    const link = within(opened).getByRole('link', { name: OWN_WORDS.validatePage })
    expect(link.getAttribute('href')).toBe('/v2/validation?sample=barcode03')
    expect(inDialog(WORDS.validateStart)).toBeEnabled()
  })

  it('a failed validation is announced at once, on the page when the dialog is closed', async () => {
    const { now } = server()
    await organisms()
    await open()
    await start()
    await userEvent.click(inDialog(WORDS.validateClose)!)
    await ends(now, 'on_demand_failed')
    await waitFor(() => expect(assertive()).toHaveTextContent(now.job.outcome_text!))
    expect(polite()).toBeEmptyDOMElement()
    await userEvent.click(within(assertive()).getByRole('button', { name: RUN_WORDS.dismiss }))
    expect(assertive()).toBeEmptyDOMElement()
    // It was let go: the dialog offers a new one.
    await open()
    expect(inDialog(WORDS.validateStart)).toBeEnabled()
  })

  it('states a refusal and what the write guard says, and starts nothing', async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    const refusal = fixture('on_demand_refusal', 'no_reads')
    const sentence = 'Changes can be made only on the machine running Nanometa Live.'
    let answer = () => Response.json(refusal, { status: 409 })
    const { fetch } = server({ [POST]: () => answer() })
    await organisms()
    const opened = await open()
    const before = requests(fetch, OFFER).length
    await userEvent.click(inDialog(WORDS.validateStart)!)
    const alert = within(opened).getByRole('alert')
    await waitFor(() => expect(alert).toHaveTextContent(`${refusal.title}${refusal.detail}`))
    // The refusal says that the offer is behind what runs.
    await waitFor(() => expect(requests(fetch, OFFER).length).toBe(before + 1))

    answer = () => Response.json({ detail: sentence, code: 'loopback', reload: false }, { status: 403 })
    await userEvent.click(inDialog(WORDS.validateStart)!)
    await waitFor(() => expect(alert).toHaveTextContent(sentence))
    expect(within(alert).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()

    answer = () => Response.json({ detail: 'The server was restarted.', code: 'restart', reload: true }, { status: 403 })
    await userEvent.click(inDialog(WORDS.validateStart)!)
    await userEvent.click(await within(alert).findByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)

    answer = () => { throw new TypeError('network') }
    await userEvent.click(inDialog(WORDS.validateStart)!)
    await waitFor(() => expect(alert).toHaveTextContent(OWN_WORDS.validateRequestFailed))
  })

  it('the offer is read again on run.status and job.done', async () => {
    const { now, fetch } = server()
    now.offer = fixture('on_demand', 'refused')
    await organisms()
    const opened = await open()
    const read = () => requests(fetch, OFFER).length
    expect(opened).toHaveTextContent(now.offer.reason!)
    for (const type of ['run.status', 'job.done', 'config.changed']) {
      const before = read()
      await emit(type)
      await waitFor(() => expect(read(), type).toBe(before + 1))
    }
    now.offer = fixture('on_demand', 'available')
    await emit('run.status')
    await waitFor(() => expect(inDialog(WORDS.validateStart)).toBeEnabled())
    // Its end is announced, so it is not asked for in between.
    const before = read()
    await act(async () => { await vi.advanceTimersByTimeAsync(3 * VALIDATION_OFFER_RECHECK_MS) })
    expect(read()).toBe(before)
  })

  it('the offer is read every 10 s while no event announces the end of its reason, and only in the open dialog', async () => {
    const { now, fetch } = server()
    now.offer = { ...fixture('on_demand', 'refused'), recheck: true }
    await organisms()
    const read = () => requests(fetch, OFFER).length
    expect(read()).toBe(0)
    await open()
    expect(read()).toBe(1)
    await act(async () => { await vi.advanceTimersByTimeAsync(VALIDATION_OFFER_RECHECK_MS) })
    expect(read()).toBe(2)
    now.offer = fixture('on_demand', 'available')
    await act(async () => { await vi.advanceTimersByTimeAsync(VALIDATION_OFFER_RECHECK_MS) })
    await waitFor(() => expect(inDialog(WORDS.validateStart)).toBeEnabled())
    now.offer = { ...fixture('on_demand', 'refused'), recheck: true }
    await userEvent.click(inDialog(WORDS.validateClose)!)
    const closed = read()
    await emit('run.status')
    await act(async () => { await vi.advanceTimersByTimeAsync(2 * VALIDATION_OFFER_RECHECK_MS) })
    expect(read()).toBe(closed)
  })

  it('the end reads the Organisms, Validation and alert queries again', async () => {
    const { now, fetch } = server()
    const { client } = await organisms()
    client.setQueryData(keys.validation('barcode03', ''), fixture('validation', 'one_sample'))
    client.setQueryData(keys.report('watched', 1, undefined), {})
    client.setQueryData(keys.alerts, fixture('alerts', 'empty'))
    await open()
    await start()
    const read = () => requests(fetch, 'GET /samples/barcode03/organisms').length
    const before = read()
    await ends(now, 'on_demand_done')
    await waitFor(() => expect(read()).toBeGreaterThan(before))
    // Not on screen here: read when a page that shows them opens.
    for (const key of [keys.validation('barcode03', ''), keys.alerts, keys.report('watched', 1, undefined)]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true)
    }
  })

  it("focus returns to the card's button", async () => {
    server()
    await organisms()
    await open(unwatched.name)
    await userEvent.click(inDialog(WORDS.validateClose)!)
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    expect(validate(unwatched.name)).toHaveFocus()
    await open()
    await userEvent.keyboard('{Escape}')
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(validate(ORGANISM)).toHaveFocus()
  })

  it('keeps the focus in the dialog when Start gives way to Cancel', async () => {
    const { now } = server()
    await organisms()
    const opened = await open()
    await start()
    await waitFor(() => expect(opened.contains(document.activeElement)).toBe(true))
    expect(inDialog(WORDS.validateCancel)).not.toHaveFocus()
    await ends(now, 'on_demand_done')
    await within(opened).findByText(now.result.sentence)
    expect(opened.contains(document.activeElement)).toBe(true)
  })

  it('the outcome stays after the server has dropped the job record', async () => {
    let gone = false
    const missing = { detail: 'This job is not known to the server.' }
    const { now } = server({
      [`GET /jobs/${JOB}`]: () => (gone ? Response.json(missing, { status: 404 }) : Response.json(now.job)),
    })
    await organisms()
    for (const [name, text] of [['on_demand_done', now.result.sentence], ['on_demand_failed', job('on_demand_failed').outcome_text!]]) {
      gone = false
      now.job = job('on_demand_running')
      await open()
      await start()
      await userEvent.click(inDialog(WORDS.validateClose)!)
      await ends(now, name)
      const region = name === 'on_demand_done' ? polite : assertive
      await waitFor(() => expect(region()).toHaveTextContent(text))
      gone = true
      await emit('job.progress')
      await emit('hello')
      await act(async () => { await vi.advanceTimersByTimeAsync(100) })
      expect(region(), name).toHaveTextContent(text)
      expect(document.body).not.toHaveTextContent(missing.detail)
    }
    expect(within(assertive()).queryByRole('link')).toBeNull()
  })

  it('a page that saw neither the end nor the record reads the result', async () => {
    let gone = false
    const missing = { detail: 'This job is not known to the server.' }
    const { now } = server({
      [`GET /jobs/${JOB}`]: () => (gone ? Response.json(missing, { status: 404 }) : Response.json(now.job)),
    })
    await organisms()
    await open()
    await start()
    await userEvent.click(inDialog(WORDS.validateClose)!)
    gone = true
    await emit('job.done')
    await waitFor(() => expect(polite()).toHaveTextContent(now.result.sentence))
    expect(within(polite()).getByRole('link', { name: OWN_WORDS.validateResult })).toBeInTheDocument()
  })

  it('a validation of which the server holds nothing is said to be unknown, politely', async () => {
    let gone = false
    const missing = { detail: 'This job is not known to the server.' }
    const { now } = server({
      [`GET /jobs/${JOB}`]: () => (gone ? Response.json(missing, { status: 404 }) : Response.json(now.job)),
      [RESULT]: json({ detail: 'No result is held.' }, 404),
    })
    await organisms()
    await open()
    await start()
    await userEvent.click(inDialog(WORDS.validateClose)!)
    gone = true
    await emit('job.done')
    await waitFor(() => expect(polite()).toHaveTextContent(missing.detail))
    expect(assertive()).toBeEmptyDOMElement()
  })

  it('keeps the sample its card was pressed in, also after Back', async () => {
    const { fetch } = server({ 'GET /samples/barcode01/organisms': json(one) })
    const { router } = await organisms('/organisms?sample=barcode01')
    await act(async () => { await router.navigate({ to: '/organisms', search: { sample: 'barcode03' } } as never) })
    await within(main()).findByRole('listitem', { name: ORGANISM })
    const opened = await open()
    await act(async () => { router.history.back() })
    await waitFor(() => expect(router.state.location.search).toMatchObject({ sample: 'barcode01' }))
    expect(opened).toHaveTextContent(WORDS.validateSample('barcode03'))
    await start()
    expect(requests(fetch, POST).map((r) => (r.body as { sample: string }).sample)).toEqual(['barcode03'])
  })

  it('offers no new validation before the outcome of the one that ended is read', async () => {
    const answer = held(() => Response.json(result('confirmed')))
    const { now } = server({ [RESULT]: answer.handler })
    await organisms()
    const opened = await open()
    await start()
    await ends(now, 'on_demand_done')
    await waitFor(() => expect(inDialog(WORDS.validateStart)).toBeDisabled())
    expect(opened).not.toHaveTextContent(WORDS.validateReady)
    answer.release()
    await within(opened).findByText(now.result.sentence)
    expect(inDialog(WORDS.validateStart)).toBeEnabled()
  })

  it('waits for the answer before it can be closed or asked again', async () => {
    const answer = held(() => Response.json(started, { status: 202 }))
    const { fetch } = server({ [POST]: answer.handler })
    await organisms()
    const opened = await open()
    await userEvent.click(inDialog(WORDS.validateStart)!)
    expect(await within(opened).findByText(WORDS.validateStarting)).toBeInTheDocument()
    expect(inDialog(WORDS.validateStart)).toBeDisabled()
    expect(inDialog(WORDS.validateClose)).toBeDisabled()
    answer.release()
    expect(await within(opened).findByRole('button', { name: WORDS.validateCancel })).toBeEnabled()
    expect(requests(fetch, POST)).toHaveLength(1)
  })

  it('an answer that arrives after the page was left is stated on the page shown', async () => {
    const refusal = fixture('on_demand_refusal', 'no_reads')
    let respond = () => Response.json(refusal, { status: 409 })
    let answer = held(() => respond())
    const { now } = server({ [POST]: (...given) => answer.handler(...given) })
    const { router } = await organisms()
    const go = (to: string) => act(async () => { await router.navigate({ to, search: (prev: object) => prev } as never) })
    await open()
    await userEvent.click(inDialog(WORDS.validateStart)!)
    await go('/validation')
    expect(screen.queryByRole('dialog')).toBeNull()
    answer.release()
    await waitFor(() => expect(assertive()).toHaveTextContent(refusal.detail))
    await userEvent.click(within(assertive()).getByRole('button', { name: RUN_WORDS.dismiss }))
    expect(assertive()).toBeEmptyDOMElement()

    respond = () => Response.json(started, { status: 202 })
    answer = held(() => respond())
    await go('/organisms')
    await within(main()).findByRole('listitem', { name: ORGANISM })
    await open()
    await userEvent.click(inDialog(WORDS.validateStart)!)
    await go('/validation')
    answer.release()
    await waitFor(() => expect(polite()).toHaveTextContent(WORDS.leftRunning(ORGANISM)))
    await ends(now, 'on_demand_done')
    await waitFor(() => expect(polite()).toHaveTextContent(now.result.sentence))
    // It was stated on the page only, so leaving the Organisms page again does not take it away.
    await go('/organisms')
    await within(main()).findByRole('listitem', { name: ORGANISM })
    await go('/validation')
    expect(polite()).toHaveTextContent(now.result.sentence)
  })

  it('has no accessibility violation open, running and ended', async () => {
    const { now } = server()
    await organisms()
    const opened = await open()
    expect(await axeViolations(opened)).toEqual([])
    await start()
    expect(await axeViolations(opened)).toEqual([])
    await ends(now, 'on_demand_done')
    await within(opened).findByText(now.result.sentence)
    expect(await axeViolations(opened)).toEqual([])
  })
})
