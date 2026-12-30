import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView, PreparationResponse, ReadinessResponse } from '../api/client'
import { PREPARATION_POLL_MS } from '../api/queries'
import { COALESCE_MS } from '../api/refresh'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const view = (name: string): PreparationResponse => structuredClone(fixture('preparation', name))
const job = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
const started = (id: string) => ({ job: { ...fixture('preparation_job_started', 'preparation').job, id } })

/** The shell's routes and the page's, by "METHOD /path". */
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
// Each write's notice is drawn beside the section that sent it.
const sectionOf = (name: string) => within(within(main()).getByRole('region', { name }))
const readinessPolite = () => sectionOf(WORDS.readinessTitle).getByRole('status', { name: OWN_WORDS.readinessNotices })
const databasePolite = () => sectionOf(WORDS.databaseTitle).getByRole('status', { name: OWN_WORDS.databaseNotices })
const runPolite = () => screen.getByRole('status', { name: OWN_WORDS.runNotices })
const runAssertive = () => screen.getByRole('alert', { name: OWN_WORDS.runNotices })
const stageOf = (stage: string) => {
  const el = document.getElementById(`prep-stage-${stage}`)
  if (el === null) throw new Error(`no stage ${stage}`)
  return el
}
const reads = (fetch: ReturnType<typeof serve>) => requests(fetch, 'GET /preparation')

async function show(body: PreparationResponse, extra: Routes = {}, url = '/preparation') {
  const fetch = serve(shell({ 'GET /preparation': json(body), ...extra }))
  const result = await renderApp({ url })
  await within(main()).findByRole('heading', { level: 1, name: OWN_WORDS.page })
  await within(main()).findByRole('list', { name: OWN_WORDS.stages })
  return { ...result, fetch }
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

describe('PreparationPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('the Preparation link opens the page and keeps the selected sample', async () => {
    serve(shell({ 'GET /preparation': json(view('default')) }))
    const { router } = await renderApp({ url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(within(nav).getByRole('group', { name: 'Set-up' })).getByRole('link', { name: 'Preparation' })
    expect(link.getAttribute('href')).toBe('/v2/preparation?sample=barcode02')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(link)
    expect(await within(main()).findByRole('heading', { level: 1, name: OWN_WORDS.page })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/preparation')
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
  })

  it('each stage shows its last record\'s level and sentence; a warnings record is never drawn as done', async () => {
    const body = view('default')
    body.stages[0].record = { ...(body.stages[0].record as NonNullable<typeof body.stages[0]['record']>),
      level: 'failed', sentence: 'SENTINEL failed sentence' }
    body.stages[0].status_label = 'Failed'
    await show(body)
    const list = within(main()).getByRole('list', { name: OWN_WORDS.stages })
    // All eight stages, in the order and by the labels sent (F13).
    expect([...list.querySelectorAll(':scope > li')].map((li) => li.id))
      .toEqual(body.stages.map((s) => `prep-stage-${s.stage}`))
    for (const stage of body.stages) {
      const item = within(stageOf(stage.stage))
      expect(item.getByRole('heading', { name: stage.label })).toBeInTheDocument()
      expect(item.getByText(stage.status_label)).toBeInTheDocument()
      if (stage.record !== null) expect(item.getByText(stage.record.sentence)).toBeInTheDocument()
      if (stage.fact !== null) expect(item.getByText(stage.fact)).toBeInTheDocument()
    }
    const level = (stage: string) => stageOf(stage).querySelector<HTMLElement>('[data-level]')
    // done, warnings, failed and not run each carry their own level and tone.
    expect(level('build_index')).toHaveAttribute('data-level', 'done')
    expect(level('build_index')).toHaveAttribute('data-tone', 'neutral')
    expect(level('download_genomes')).toHaveAttribute('data-level', 'warnings')
    expect(level('download_genomes')).toHaveAttribute('data-tone', 'caution')
    expect(level('verify_db')).toHaveAttribute('data-level', 'failed')
    expect(level('verify_db')).toHaveAttribute('data-tone', 'caution')
    expect(level('cache_taxonomy')).toHaveAttribute('data-level', 'none')
    // A warnings record never looks like done: another label and another icon.
    const warnings = level('download_genomes') as HTMLElement
    const done = level('build_index') as HTMLElement
    expect(warnings.textContent).not.toBe(done.textContent)
    expect(warnings.querySelector('svg')?.getAttribute('class')).not.toBe(done.querySelector('svg')?.getAttribute('class'))
    // The record's details (the genomes that could not be fetched) are listed.
    expect(within(stageOf('download_genomes')).getByText('Yersinia pestis')).toBeInTheDocument()
    expect(await axeViolations(main())).toEqual([])
  })

  it('Run sends the stage; Run All sends skip_existing from the checkbox, on by default', async () => {
    let n = 0
    const { fetch } = await show(view('default'), {
      'POST /preparation/run': () => { n += 1; return Response.json(started(`run${n}`), { status: 202 }) },
      'GET /jobs/run1': () => Response.json(job('preparation_done', 'run1')),
      'GET /jobs/run2': () => Response.json(job('preparation_done', 'run2')),
      'GET /jobs/run3': () => Response.json(job('preparation_done', 'run3')),
    })
    const stage = within(stageOf('build_index'))
    fireEvent.click(stage.getByRole('button', { name: OWN_WORDS.runStage('Building taxonomy index') }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/run').map((r) => r.body)).toEqual([{ stage: 'build_index' }]))
    await within(runPolite()).findByText(job('preparation_done', 'run1').outcome_text as string)

    const skip = within(main()).getByRole('checkbox', { name: WORDS.skipExisting })
    expect(skip).toBeChecked()
    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/run')).toHaveLength(2))
    expect(requests(fetch, 'POST /preparation/run')[1].body).toEqual({ stage: 'all', skip_existing: true })
    await waitFor(() => expect(within(main()).getByRole('button', { name: OWN_WORDS.runAll })).not.toBeDisabled())

    fireEvent.click(skip)
    expect(skip).not.toBeChecked()
    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/run')).toHaveLength(3))
    expect(requests(fetch, 'POST /preparation/run')[2].body).toEqual({ stage: 'all', skip_existing: false })
  })

  it('a running job shows progress and Cancel; a busy refusal names who runs and offers no Cancel', async () => {
    let current: JobView = job('preparation_running', 'p1')
    let busy = false
    const { fetch } = await show(view('default'), {
      'POST /preparation/run': () => (busy
        ? Response.json(fixture('preparation_refusal', 'busy'), { status: 409 })
        : Response.json(started('p1'), { status: 202 })),
      'GET /jobs/p1': () => Response.json(current),
      'POST /jobs/p1/cancel': () => Response.json(current, { status: 202 }),
    })
    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    await within(runPolite()).findByText(current.progress_text as string)
    // While it runs, no second run can be asked for.
    expect(within(main()).getByRole('button', { name: OWN_WORDS.runAll })).toBeDisabled()
    expect(within(stageOf('verify_db')).getByRole('button', { name: OWN_WORDS.runStage('Verifying Kraken2 database') })).toBeDisabled()

    fireEvent.click(within(runPolite()).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(requests(fetch, 'POST /jobs/p1/cancel')).toHaveLength(1))
    current = job('preparation_cancelled', 'p1')
    await emit('job.done')
    await within(runPolite()).findByText(current.outcome_text as string)
    expect(within(runPolite()).queryByRole('button', { name: WORDS.cancel })).toBeNull()

    busy = true
    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    const refusal = fixture('preparation_refusal', 'busy')
    await within(runAssertive()).findByText(refusal.detail)
    expect(within(runAssertive()).getByText(refusal.title)).toBeInTheDocument()
    expect(within(main()).queryByRole('button', { name: WORDS.cancel })).toBeNull()
  })

  it('a preparation running on the server is taken up when the page opens', async () => {
    const running = job('preparation_running', 'p9')
    await show(view('running'), {
      'GET /jobs': json({ jobs: [job('watchlist_verify_running', 'w1'), running] }),
      'GET /jobs/p9': () => Response.json(running),
    })
    await within(runPolite()).findByText(running.progress_text as string)
    expect(within(runPolite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
  })

  it('a job of this page holds the page\'s other controls, and the page does not tell the operator to cancel it "there"', async () => {
    const body = view('default')
    body.running = { holder: 'v2', what: 'Download one genome', sentence: 'SENTINEL running from /v2' }
    const download: JobView = { ...job('preparation_running', 'g9'), kind: 'genome_download', progress_text: 'SENTINEL fetching' }
    await show(body, {
      'GET /jobs': json({ jobs: [download] }),
      'GET /jobs/g9': () => Response.json(download),
    })
    await within(main()).findByText('SENTINEL fetching')
    expect(within(main()).queryByText('SENTINEL running from /v2')).toBeNull()
    expect(within(main()).getByRole('button', { name: OWN_WORDS.runAll })).toBeDisabled()
    expect(within(stageOf('verify_db')).getByRole('button', { name: OWN_WORDS.runStage('Verifying Kraken2 database') })).toBeDisabled()
    expect(sectionOf(WORDS.genomesTitle).getByRole('button', { name: WORDS.removeAll })).toBeDisabled()
    const imports = sectionOf(WORDS.importTitle)
    fireEvent.change(imports.getByRole('textbox', { name: WORDS.directory }), { target: { value: '/data/genomes' } })
    expect(imports.getByRole('button', { name: WORDS.importFromDirectory })).toBeDisabled()
  })

  it('a running preparation of this page holds a row\'s Download', async () => {
    const running = job('preparation_running', 'p9')
    await show(view('default'), {
      'GET /jobs': json({ jobs: [running] }),
      'GET /jobs/p9': () => Response.json(running),
    })
    await within(runPolite()).findByText(running.progress_text as string)
    const genomes = sectionOf(WORDS.genomesTitle)
    const row = view('default').genomes?.rows[0]
    expect(genomes.getByRole('button', { name: OWN_WORDS.downloadOf(row?.name ?? '') })).toBeDisabled()
  })

  it('a view in the error state keeps a running job\'s progress and Cancel', async () => {
    const running = job('preparation_running', 'p9')
    serve(shell({
      'GET /preparation': json(view('error')),
      'GET /jobs': json({ jobs: [running] }),
      'GET /jobs/p9': () => Response.json(running),
    }))
    await renderApp({ url: '/preparation' })
    await within(main()).findByText(view('error').message as string)
    await within(runPolite()).findByText(running.progress_text as string)
    expect(within(runPolite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
  })

  it('the database section shows the profile, the coverage warnings, and saves or clears the override', async () => {
    const body = view('default')
    const db = body.database as NonNullable<PreparationResponse['database']>
    const { fetch } = await show(body, {
      'PUT /preparation/profile-override': json(fixture('preparation_changed', 'override_applied')),
      'DELETE /preparation/profile-override': json(fixture('preparation_changed', 'override_cleared')),
    })
    const section = within(within(main()).getByRole('region', { name: WORDS.databaseTitle }))
    expect(section.getByText(db.type_text)).toBeInTheDocument()
    expect(section.getByText(db.mapping_count_text)).toBeInTheDocument()
    expect(section.getByText(db.name as string)).toBeInTheDocument()
    expect(section.getByText(db.coverage_summary as string)).toBeInTheDocument()
    for (const line of db.coverage_warnings) expect(section.getByText(line)).toBeInTheDocument()

    // The selects open on the profile held.
    const taxids = section.getByRole('combobox', { name: WORDS.taxonomyIds })
    const names = section.getByRole('combobox', { name: WORDS.organismNames })
    expect(taxids).toHaveValue('true')
    expect(names).toHaveValue('gtdb')
    fireEvent.change(taxids, { target: { value: 'false' } })
    fireEvent.click(section.getByRole('button', { name: WORDS.applyOverride }))
    await within(databasePolite()).findByText(fixture('preparation_changed', 'override_applied').sentence)
    expect(requests(fetch, 'PUT /preparation/profile-override').map((r) => r.body))
      .toEqual([{ taxids_are_ncbi: false, nomenclature: 'gtdb' }])
    // The page is read again after the change.
    await waitFor(() => expect(reads(fetch).length).toBeGreaterThan(1))

    fireEvent.click(section.getByRole('button', { name: WORDS.clear }))
    await within(databasePolite()).findByText(fixture('preparation_changed', 'override_cleared').sentence)
    expect(requests(fetch, 'DELETE /preparation/profile-override')).toHaveLength(1)
  })

  it('the readiness rows\' Fix links go to their stage; the database row links to the Configuration page', async () => {
    const readiness: ReadinessResponse = structuredClone(fixture('readiness', 'critical_failure'))
    readiness.checks.push(
      { name: 'DB Taxonomy Index', passed: false, severity: 'critical', message: 'SENTINEL no index' },
      { name: 'Watchlist Genomes', passed: false, severity: 'warning', message: 'SENTINEL genomes missing' },
      { name: 'BLAST Databases', passed: true, severity: 'warning', message: 'SENTINEL blast ok' },
    )
    await show(view('default'), { 'GET /run/readiness': json(readiness) }, '/preparation?sample=barcode02')
    const rows = within(within(main()).getByRole('list', { name: OWN_WORDS.readinessRows }))
    const row = (name: string) => within(rows.getByText(name).closest('li') as HTMLElement)
    await rows.findByText('SENTINEL no index')
    // The summary is the badge's label as sent.
    expect(within(main()).getByText(readiness.badge.label)).toBeInTheDocument()

    const fix = row('DB Taxonomy Index').getByRole('link', { name: WORDS.fix })
    expect(fix).toHaveAttribute('href', '#prep-stage-build_index')
    expect(fix).toHaveAttribute('title', WORDS.fixTitle('DB Taxonomy Index'))
    fireEvent.click(fix)
    expect(stageOf('build_index')).toHaveFocus()
    expect(row('Watchlist Genomes').getByRole('link', { name: WORDS.fix }))
      .toHaveAttribute('href', '#prep-stage-download_genomes')
    // A passed row offers no Fix, and says PASS.
    expect(row('BLAST Databases').queryByRole('link', { name: WORDS.fix })).toBeNull()
    expect(row('BLAST Databases').getByText(WORDS.pass)).toBeInTheDocument()
    // A row no stage addresses offers no Fix.
    expect(row('Database Memory').queryByRole('link')).toBeNull()

    const config = row('Kraken2 Database').getByRole('link', { name: WORDS.openConfiguration })
    expect(config).toHaveAttribute('href', '/v2/configuration?sample=barcode02')
  })

  it('an interrupted bundle import\'s row links to the Deployment page', async () => {
    const readiness: ReadinessResponse = structuredClone(fixture('readiness', 'critical_failure'))
    readiness.checks.push({ name: 'Bundle Import', passed: false, severity: 'critical', message: 'SENTINEL import stopped' })
    await show(view('default'), { 'GET /run/readiness': json(readiness) }, '/preparation?sample=barcode02')
    const rows = within(within(main()).getByRole('list', { name: OWN_WORDS.readinessRows }))
    const row = within((await rows.findByText('SENTINEL import stopped')).closest('li') as HTMLElement)
    expect(row.getByRole('link', { name: WORDS.fix })).toHaveAttribute('href', '/v2/deployment?sample=barcode02')
  })

  it('Open Deployment leads to the Deployment page', async () => {
    const { router } = await show(view('default'), {
      'GET /deployment': json(fixture('deployment', 'default')),
    }, '/preparation?sample=barcode02')
    const link = within(main()).getByRole('link', { name: WORDS.openDeployment })
    expect(link).toHaveAttribute('href', '/v2/deployment?sample=barcode02')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(link)
    await waitFor(() => expect(router.state.location.pathname).toBe('/deployment'))
  })

  it('Check Everything submits and the rows refetch', async () => {
    const before = fixture('readiness', 'not_checked')
    const after = fixture('readiness', 'critical_failure')
    let current: ReadinessResponse = before
    const { fetch } = await show(view('default'), {
      'GET /run/readiness': () => Response.json(current),
      'POST /preparation/readiness-check': () => {
        current = after
        return Response.json(fixture('preparation_changed', 'readiness_check'), { status: 202 })
      },
    })
    await within(main()).findByText(WORDS.noChecks)
    const asked = requests(fetch, 'GET /run/readiness').length
    fireEvent.click(within(main()).getByRole('button', { name: WORDS.checkEverything }))
    await within(readinessPolite()).findByText(fixture('preparation_changed', 'readiness_check').sentence)
    expect(requests(fetch, 'POST /preparation/readiness-check')).toHaveLength(1)
    await within(main()).findByText(after.checks[0].message)
    expect(requests(fetch, 'GET /run/readiness').length).toBeGreaterThan(asked)
  })

  it('the page refetches every 10 s while visible, and on job.done of a job that can change it', async () => {
    let jobs: JobView[] = []
    const { fetch } = await show(view('default'), { 'GET /jobs': () => Response.json({ jobs }) })
    const first = reads(fetch).length
    await act(async () => { await vi.advanceTimersByTimeAsync(PREPARATION_POLL_MS) })
    await waitFor(() => expect(reads(fetch).length).toBe(first + 1))

    // An export's end changes no preparation (job.done carries no kind; GET /jobs names it).
    jobs = [{ ...job('export_done', 'e1') }]
    await emit('job.done')
    await waitFor(() => expect(requests(fetch, 'GET /jobs').length).toBeGreaterThan(1))
    await act(async () => { await vi.advanceTimersByTimeAsync(50) })
    expect(reads(fetch).length).toBe(first + 1)
    // A preparation made elsewhere (another tab) ended: the page is read again.
    jobs = [...jobs, job('preparation_done', 'p2')]
    await emit('job.done')
    await waitFor(() => expect(reads(fetch).length).toBe(first + 2))
    // The run status does not change the preparation.
    await emit('run.status')
    expect(reads(fetch).length).toBe(first + 2)

    // A hidden page is not read on the interval.
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    await act(async () => { document.dispatchEvent(new Event('visibilitychange')) })
    await act(async () => { await vi.advanceTimersByTimeAsync(PREPARATION_POLL_MS * 2) })
    expect(reads(fetch).length).toBe(first + 2)
    visibility.mockRestore()
  })

  it('a 403 offers Reload only when reload is true', async () => {
    const answers = [
      json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, 403),
      json({ detail: 'SENTINEL loopback', code: 'loopback', reload: false }, 403),
    ]
    await show(view('default'), {
      'POST /preparation/run': (url, init) => (answers.shift() as typeof answers[0])(url, init),
    })
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    await within(runAssertive()).findByText('SENTINEL restart')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      .click(within(runAssertive()).getByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)

    fireEvent.click(within(main()).getByRole('button', { name: OWN_WORDS.runAll }))
    await within(runAssertive()).findByText('SENTINEL loopback')
    expect(within(runAssertive()).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()
  })

  it('a page that cannot be read states its error', async () => {
    const body = view('error')
    serve(shell({ 'GET /preparation': json(body) }))
    await renderApp({ url: '/preparation' })
    expect(await within(main()).findByText(body.message as string)).toBeInTheDocument()
    // The readiness checklist stays, with its own notice region.
    expect(readinessPolite()).toBeInTheDocument()
  })
})
