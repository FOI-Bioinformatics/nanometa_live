import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigFoldersResponse, DeploymentResponse, JobView } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { WORDS as FOLDER_WORDS } from '../components/folderWords'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const view = (name: string): DeploymentResponse => structuredClone(fixture('deployment', name))
const job = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
const started = (id: string) => ({ job: { ...fixture('deployment_job_started', 'bundle_export').job, id } })
const defaults = fixture('deployment_defaults', 'default')
/** An engine's label as its accessible name reads it (white space collapsed). */
const named = (label: string) => label.replace(/\s+/g, ' ')
const estimate = fixture('deployment_estimate', 'default')

const FOLDER: ConfigFoldersResponse = {
  path: '/data/bundles', parent: '/data', more: null, error: null,
  folders: [{ name: 'old', path: '/data/bundles/old', link: false }], files: [],
}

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
    'GET /deployment/defaults': json(defaults),
    'GET /deployment/estimate': json(estimate),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const exportSection = () => within(within(main()).getByRole('region', { name: WORDS.exportTitle }))
const exportPolite = () => screen.getByRole('status', { name: OWN_WORDS.exportNotices })
const exportAssertive = () => screen.getByRole('alert', { name: OWN_WORDS.exportNotices })
const exportButton = () => exportSection().getByRole('button', { name: WORDS.exportTitle })
/** The defaults are read: the folder holds them and Export can be pressed. */
const ready = () => waitFor(() => expect(exportSection().getByRole('textbox', { name: WORDS.saveTo })).toHaveValue(defaults.folder))

async function show(body: DeploymentResponse, extra: Routes = {}, url = '/deployment') {
  const fetch = serve(shell({ 'GET /deployment': json(body), ...extra }))
  const result = await renderApp({ url })
  await within(main()).findByRole('heading', { level: 1, name: WORDS.page })
  await within(main()).findByRole('radiogroup', { name: WORDS.containerization })
  return { ...result, fetch }
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

describe('DeploymentPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('the Deployment link opens the page and keeps the selected sample', async () => {
    serve(shell({ 'GET /deployment': json(view('default')) }))
    const { router } = await renderApp({ url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(within(nav).getByRole('group', { name: 'Set-up' })).getByRole('link', { name: 'Deployment' })
    expect(link.getAttribute('href')).toBe('/v2/deployment?sample=barcode02')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(link)
    expect(await within(main()).findByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/deployment')
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    expect(within(main()).getByText(OWN_WORDS.pageHelp)).toBeInTheDocument()
    await exportSection().findByText(WORDS.exportHelp)
    expect(await axeViolations(main())).toEqual([])
  })

  it('engine choice shows its platform sentence; pre-warm only for conda, target platform only for docker and singularity', async () => {
    const body = view('default')
    const { fetch } = await show(body)
    const engines = within(within(main()).getByRole('radiogroup', { name: WORDS.containerization }))
    const [conda, docker, singularity] = body.engines
    // Each engine by its label as sent; an engine whose tool is absent cannot be chosen.
    expect(engines.getByRole('radio', { name: named(conda.label) })).toBeChecked()
    expect(engines.getByRole('radio', { name: named(docker.label) })).not.toBeDisabled()
    expect(engines.getByRole('radio', { name: named(singularity.label) })).toBeDisabled()
    // Conda: the platform sentence, the pre-warm checkbox (off), no target platform.
    const note = () => exportSection().getByRole('note')
    expect(note()).toHaveTextContent(conda.platform_sentence)
    expect(within(note()).getByText(conda.platform_lead.trim())).toBeInTheDocument()
    expect(exportSection().getByRole('checkbox', { name: WORDS.preWarm })).not.toBeChecked()
    expect(exportSection().queryByRole('combobox', { name: WORDS.targetPlatform })).toBeNull()

    fireEvent.click(engines.getByRole('radio', { name: named(docker.label) }))
    await waitFor(() => expect(note()).toHaveTextContent(docker.platform_sentence))
    expect(exportSection().queryByRole('checkbox', { name: WORDS.preWarm })).toBeNull()
    const platform = exportSection().getByRole('combobox', { name: WORDS.targetPlatform })
    expect(platform).toHaveValue(body.target_platforms[0].value)
    // The estimate follows the engine.
    await waitFor(() => expect(requests(fetch, 'GET /deployment/estimate').at(-1)?.url.searchParams.get('engine')).toBe('docker'))
  })

  it('a folder and file name typed before the defaults arrive are kept; an untouched field takes its default', async () => {
    // On a loaded CI runner the defaults came after the fields were typed
    // and replaced them, and the bundle was written to the home folder
    // (PR #104, 2026-12-15).
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => { release = resolve })
    await show(view('default'), {
      'GET /deployment/defaults': async () => { await held; return Response.json(defaults) },
    })
    const folder = exportSection().getByRole('textbox', { name: WORDS.saveTo })
    const filename = exportSection().getByRole('textbox', { name: WORDS.filename })
    fireEvent.change(folder, { target: { value: '/data/typed' } })
    await act(async () => { release(); await vi.advanceTimersByTimeAsync(0) })
    await waitFor(() => expect(filename).toHaveValue(defaults.filename))
    expect(folder).toHaveValue('/data/typed')
  })

  it('a field cleared before the defaults arrive stays as the operator left it', async () => {
    // Playwright's fill clears a field and then types into it; a default
    // set in between was kept, and the typed folder was written after it
    // (PR #104, 2026-12-15).
    let release: () => void = () => {}
    const held = new Promise<void>((resolve) => { release = resolve })
    await show(view('default'), {
      'GET /deployment/defaults': async () => { await held; return Response.json(defaults) },
    })
    const folder = exportSection().getByRole('textbox', { name: WORDS.saveTo })
    const filename = exportSection().getByRole('textbox', { name: WORDS.filename })
    fireEvent.change(folder, { target: { value: 'x' } })
    fireEvent.change(folder, { target: { value: '' } })
    await act(async () => { release(); await vi.advanceTimersByTimeAsync(0) })
    await waitFor(() => expect(filename).toHaveValue(defaults.filename))
    expect(folder).toHaveValue('')
  })

  it('the folder comes from the defaults and the folder browser; the estimate follows the options', async () => {
    const { fetch } = await show(view('default'), { 'GET /config/folders': json(FOLDER) })
    const folder = exportSection().getByRole('textbox', { name: WORDS.saveTo })
    await waitFor(() => expect(folder).toHaveValue(defaults.folder))
    expect(exportSection().getByRole('textbox', { name: WORDS.filename })).toHaveValue(defaults.filename)
    await exportSection().findByText(estimate.text)
    expect(requests(fetch, 'GET /deployment/estimate')[0].url.searchParams.get('engine')).toBe('conda')
    expect(requests(fetch, 'GET /deployment/estimate')[0].url.searchParams.get('pre_warm')).toBe('false')

    fireEvent.click(exportSection().getByRole('button', { name: WORDS.browseFolder }))
    const dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    await within(dialog).findByText('old')
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('path')).toBe(defaults.folder)
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(folder).toHaveValue('/data/bundles'))

    fireEvent.click(exportSection().getByRole('checkbox', { name: WORDS.preWarm }))
    await waitFor(() => expect(requests(fetch, 'GET /deployment/estimate').at(-1)?.url.searchParams.get('pre_warm')).toBe('true'))
  })

  it('Export starts a job with progress and Cancel; a cancelled job says nothing was written', async () => {
    let current: JobView = job('bundle_export_checking', 'e1')
    const { fetch } = await show(view('default'), {
      'POST /deployment/export': () => Response.json(started('e1'), { status: 202 }),
      'GET /jobs/e1': () => Response.json(current),
      'POST /jobs/e1/cancel': () => Response.json(current, { status: 202 }),
    })
    await ready()
    // Dash's note under the button: a large export takes minutes, with progress below.
    expect(exportSection().getByText(WORDS.exportNote)).toBeInTheDocument()
    fireEvent.click(exportButton())
    await waitFor(() => expect(requests(fetch, 'POST /deployment/export').map((r) => r.body)).toEqual([{
      folder: defaults.folder, filename: defaults.filename, engine: 'conda', pre_warm: false,
      target_platform: null, replace: false, accept_warnings: null,
    }]))
    await within(exportPolite()).findByText(current.progress_text as string)
    // While it runs no second export can be asked for.
    expect(exportButton()).toBeDisabled()

    fireEvent.click(within(exportPolite()).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(requests(fetch, 'POST /jobs/e1/cancel')).toHaveLength(1))
    current = job('bundle_export_cancelled', 'e1')
    await emit('job.done')
    await within(exportPolite()).findByText(current.outcome_text as string)
    expect(within(exportPolite()).queryByRole('button', { name: WORDS.cancel })).toBeNull()
    await waitFor(() => expect(exportButton()).not.toBeDisabled())
  })

  it('a written bundle states its file, size and warnings on this machine', async () => {
    const done = job('bundle_export_with_warnings', 'e2')
    const detail = fixture('deployment_detail', 'export_written')
    await show(view('default'), {
      'POST /deployment/export': () => Response.json(started('e2'), { status: 202 }),
      'GET /jobs/e2': () => Response.json(done),
      'GET /deployment/jobs/e2': json(detail),
    })
    await ready()
    fireEvent.click(exportButton())
    await within(exportPolite()).findByText(done.outcome_text as string)
    await within(exportPolite()).findByText(detail.path as string)
    expect(within(exportPolite()).getByText(detail.size_text as string)).toBeInTheDocument()
    expect(within(exportPolite()).getByText(WORDS.mayBeIncomplete)).toBeInTheDocument()
    const warnings = within(within(exportPolite()).getByRole('list', { name: OWN_WORDS.exportWarnings }))
    for (const w of detail.warnings) expect(warnings.getByText(w)).toBeInTheDocument()
    // A bundle with warnings is a caution, never drawn as success.
    expect(within(exportPolite()).getByText(done.outcome_text as string).closest('[data-tone]'))
      .toHaveAttribute('data-tone', 'caution')
  })

  it('readiness warnings open a confirmation listing them; Export anyway sends their names', async () => {
    let n = 0
    const confirm = fixture('deployment_detail', 'export_to_confirm')
    const { fetch } = await show(view('default'), {
      'POST /deployment/export': () => { n += 1; return Response.json(started(`e${n}`), { status: 202 }) },
      'GET /jobs/e1': () => Response.json(job('bundle_export_to_confirm', 'e1')),
      'GET /deployment/jobs/e1': json(confirm),
      'GET /jobs/e2': () => Response.json(job('bundle_export_written', 'e2')),
      'GET /deployment/jobs/e2': json(fixture('deployment_detail', 'export_written')),
    })
    await ready()
    fireEvent.click(exportButton())
    const list = within(await exportSection().findByRole('list', { name: OWN_WORDS.warningsList }))
    for (const w of confirm.needs_confirmation) {
      expect(list.getByText(w.name)).toBeInTheDocument()
      expect(list.getByText(w.message, { exact: false })).toBeInTheDocument()
    }
    expect(exportSection().getByText(WORDS.setupIncomplete.trim())).toBeInTheDocument()
    // A confirmation is not a success: no outcome is drawn as written.
    const outcome = within(exportPolite()).queryByText(job('bundle_export_to_confirm', 'e1').outcome_text as string)
    expect(outcome?.closest('[data-tone]')?.getAttribute('data-tone') ?? 'caution').toBe('caution')

    const anyway = exportSection().getByRole('button', { name: WORDS.exportIncomplete })
    expect(anyway).toBeDisabled()
    fireEvent.click(exportSection().getByRole('checkbox', { name: WORDS.understandIncomplete }))
    expect(anyway).not.toBeDisabled()
    fireEvent.click(anyway)
    await waitFor(() => expect(requests(fetch, 'POST /deployment/export')).toHaveLength(2))
    expect((requests(fetch, 'POST /deployment/export')[1].body as { accept_warnings: string[] }).accept_warnings)
      .toEqual(confirm.needs_confirmation.map((w) => w.name))
    await within(exportPolite()).findByText(job('bundle_export_written', 'e2').outcome_text as string)
    expect(exportSection().queryByRole('list', { name: OWN_WORDS.warningsList })).toBeNull()
  })

  it('critical problems are listed and offer no export anyway', async () => {
    const critical = fixture('deployment_detail', 'export_critical')
    await show(view('default'), {
      'POST /deployment/export': () => Response.json(started('e1'), { status: 202 }),
      'GET /jobs/e1': () => Response.json(job('bundle_export_critical', 'e1')),
      'GET /deployment/jobs/e1': json(critical),
    })
    await ready()
    fireEvent.click(exportButton())
    const list = within(await exportSection().findByRole('list', { name: OWN_WORDS.blockersList }))
    for (const b of critical.blockers) expect(list.getByText(b)).toBeInTheDocument()
    expect(exportSection().getByText(WORDS.cannotExport.trim())).toBeInTheDocument()
    expect(exportSection().queryByRole('button', { name: WORDS.exportIncomplete })).toBeNull()
  })

  it('an export stopped by a missing prerequisite states why and is not drawn as written', async () => {
    const refused = fixture('deployment_detail', 'export_refused')
    const outcome = job('bundle_export_prerequisite', 'e1').outcome_text as string
    await show(view('default'), {
      'POST /deployment/export': () => Response.json(started('e1'), { status: 202 }),
      'GET /jobs/e1': () => Response.json(job('bundle_export_prerequisite', 'e1')),
      'GET /deployment/jobs/e1': json(refused),
    })
    await ready()
    fireEvent.click(exportButton())
    await within(exportPolite()).findByText(refused.refusal as string)
    expect(within(exportPolite()).getByText(WORDS.cannotExport.trim())).toBeInTheDocument()
    // A caution, as a critical problem is; a written bundle is plain (neutral).
    const box = within(exportPolite()).getByText(outcome).closest('[data-tone]')
    expect(box?.getAttribute('data-tone')).toBe('caution')
    expect(within(exportPolite()).queryByText(OWN_WORDS.bundleFile, { exact: false })).toBeNull()
    expect(exportSection().queryByRole('button', { name: WORDS.exportIncomplete })).toBeNull()
  })

  it('an exists refusal offers Replace; a busy refusal names who runs', async () => {
    const answers = [
      json(fixture('deployment_refusal', 'exists'), 409),
      () => Response.json(started('e1'), { status: 202 }),
      json(fixture('deployment_refusal', 'busy'), 409),
    ]
    const { fetch } = await show(view('default'), {
      'POST /deployment/export': (url, init) => (answers.shift() as typeof answers[0])(url, init),
      'GET /jobs/e1': () => Response.json(job('bundle_export_written', 'e1')),
      'GET /deployment/jobs/e1': json(fixture('deployment_detail', 'export_written')),
    })
    await ready()
    fireEvent.click(exportButton())
    const exists = fixture('deployment_refusal', 'exists')
    await within(exportAssertive()).findByText(exists.detail)
    fireEvent.click(within(exportAssertive()).getByRole('button', { name: OWN_WORDS.replaceOffer }))
    await waitFor(() => expect(requests(fetch, 'POST /deployment/export')).toHaveLength(2))
    expect((requests(fetch, 'POST /deployment/export')[1].body as { replace: boolean }).replace).toBe(true)
    await within(exportPolite()).findByText(job('bundle_export_written', 'e1').outcome_text as string)

    fireEvent.click(exportButton())
    const busy = fixture('deployment_refusal', 'busy')
    await within(exportAssertive()).findByText(busy.detail)
    expect(within(exportAssertive()).getByText(busy.title)).toBeInTheDocument()
    expect(within(exportAssertive()).queryByRole('button', { name: OWN_WORDS.replaceOffer })).toBeNull()
  })

  it('during a run the export section states export_during_run before Export is pressed', async () => {
    const body = view('running')
    await show(body)
    await ready()
    expect(exportSection().getByText(body.export_during_run as string)).toBeInTheDocument()
    // A preparation running elsewhere is stated with the server's sentence.
    expect(within(main()).getByText((body.running as NonNullable<typeof body.running>).sentence)).toBeInTheDocument()
    expect(exportButton()).not.toBeDisabled()
  })

  it('on another computer the page shows the short outcome and no path', async () => {
    const loopback = { detail: 'Bundle folders and sizes can be read only on the machine running Nanometa Live.', code: 'loopback', reload: false }
    const { fetch } = await show(view('default'), {
      'GET /deployment/defaults': json(loopback, 403),
      'GET /deployment/estimate': json(loopback, 403),
    })
    // The defaults are this machine's: the folder stays empty, the sentence says why
    // and nothing can be exported without a folder.
    await exportSection().findByText(loopback.detail)
    expect(exportSection().getByRole('textbox', { name: WORDS.saveTo })).toHaveValue('')
    expect(exportButton()).toBeDisabled()
    expect(requests(fetch, 'GET /deployment/defaults')).toHaveLength(1)
  })

  it('an export ended elsewhere shows only its short outcome when the details are refused', async () => {
    const loopback = { detail: 'SENTINEL loopback', code: 'loopback', reload: false }
    const running = job('bundle_export_checking', 'e9')
    let current: JobView = running
    await show(view('default'), {
      'GET /deployment/defaults': json(loopback, 403),
      'GET /deployment/estimate': json(loopback, 403),
      'GET /jobs': () => Response.json({ jobs: [current] }),
      'GET /jobs/e9': () => Response.json(current),
      'GET /deployment/jobs/e9': json(loopback, 403),
    })
    await within(exportPolite()).findByText(running.progress_text as string)
    current = job('bundle_export_written', 'e9')
    await emit('job.done')
    await within(exportPolite()).findByText(current.outcome_text as string)
    await act(async () => { await vi.advanceTimersByTimeAsync(50) })
    expect(within(main()).queryByText(fixture('deployment_detail', 'export_written').path as string)).toBeNull()
  })

  it('a running export is taken up from GET /jobs when the page opens', async () => {
    const running = job('bundle_export_checking', 'e9')
    await show(view('default'), {
      'GET /jobs': json({ jobs: [job('watchlist_verify_running', 'w1'), running] }),
      'GET /jobs/e9': () => Response.json(running),
    })
    await within(exportPolite()).findByText(running.progress_text as string)
    expect(within(exportPolite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
    expect(exportButton()).toBeDisabled()
  })

  it('a 403 offers Reload only when reload is true', async () => {
    const answers = [
      json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, 403),
      json({ detail: 'SENTINEL loopback', code: 'loopback', reload: false }, 403),
    ]
    await show(view('default'), {
      'POST /deployment/export': (url, init) => (answers.shift() as typeof answers[0])(url, init),
    })
    await ready()
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    fireEvent.click(exportButton())
    await within(exportAssertive()).findByText('SENTINEL restart')
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      .click(within(exportAssertive()).getByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)

    fireEvent.click(exportButton())
    await within(exportAssertive()).findByText('SENTINEL loopback')
    expect(within(exportAssertive()).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()
  })

  it('focus returns to Browse when the folder browser closes', async () => {
    await show(view('default'), { 'GET /config/folders': json(FOLDER) })
    await ready()
    const browse = exportSection().getByRole('button', { name: WORDS.browseFolder })
    fireEvent.click(browse)
    let dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(browse))

    fireEvent.click(browse)
    dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    await within(dialog).findByText('old')
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(document.activeElement).toBe(browse))
  })

  it('after navigating away and back, Export Incomplete Bundle resends the confirmed request', async () => {
    let n = 0
    const confirm = fixture('deployment_detail', 'export_to_confirm')
    const { fetch, router } = await show(view('default'), {
      'POST /deployment/export': () => { n += 1; return Response.json(started(`e${n}`), { status: 202 }) },
      'GET /jobs/e1': () => Response.json(job('bundle_export_to_confirm', 'e1')),
      'GET /deployment/jobs/e1': json(confirm),
      'GET /jobs/e2': () => Response.json(job('bundle_export_written', 'e2')),
      'GET /deployment/jobs/e2': json(fixture('deployment_detail', 'export_written')),
    })
    await ready()
    const docker = view('default').engines[1]
    fireEvent.click(within(exportSection().getByRole('radiogroup', { name: WORDS.containerization }))
      .getByRole('radio', { name: named(docker.label) }))
    fireEvent.change(exportSection().getByRole('textbox', { name: WORDS.saveTo }), { target: { value: '/x' } })
    fireEvent.click(exportButton())
    await exportSection().findByRole('list', { name: OWN_WORDS.warningsList })
    const first = requests(fetch, 'POST /deployment/export')[0].body as Record<string, unknown>
    expect(first).toMatchObject({ folder: '/x', engine: 'docker', target_platform: 'linux/amd64' })

    // Away and back: the form starts again from the defaults, the confirmation stays.
    await act(async () => { await router.navigate({ to: '/qc' }) })
    await act(async () => { await router.navigate({ to: '/deployment' }) })
    await ready()
    expect(within(exportSection().getByRole('radiogroup', { name: WORDS.containerization }))
      .getByRole('radio', { name: named(view('default').engines[0].label) })).toBeChecked()
    await exportSection().findByRole('list', { name: OWN_WORDS.warningsList })
    fireEvent.click(exportSection().getByRole('checkbox', { name: WORDS.understandIncomplete }))
    fireEvent.click(exportSection().getByRole('button', { name: WORDS.exportIncomplete }))
    await waitFor(() => expect(requests(fetch, 'POST /deployment/export')).toHaveLength(2))
    expect(requests(fetch, 'POST /deployment/export')[1].body)
      .toEqual({ ...first, accept_warnings: confirm.needs_confirmation.map((w) => w.name) })
  })

  it('after navigating away and back, Replace resends the refused request with replace set', async () => {
    const answers = [
      json(fixture('deployment_refusal', 'exists'), 409),
      () => Response.json(started('e1'), { status: 202 }),
    ]
    const { fetch, router } = await show(view('default'), {
      'POST /deployment/export': (url, init) => (answers.shift() as typeof answers[0])(url, init),
      'GET /jobs/e1': () => Response.json(job('bundle_export_written', 'e1')),
      'GET /deployment/jobs/e1': json(fixture('deployment_detail', 'export_written')),
    })
    await ready()
    fireEvent.change(exportSection().getByRole('textbox', { name: WORDS.filename }), { target: { value: 'field.tar.gz' } })
    fireEvent.click(exportButton())
    await within(exportAssertive()).findByText(fixture('deployment_refusal', 'exists').detail)
    const first = requests(fetch, 'POST /deployment/export')[0].body as Record<string, unknown>
    await act(async () => { await router.navigate({ to: '/qc' }) })
    await act(async () => { await router.navigate({ to: '/deployment' }) })
    await ready()
    fireEvent.click(await within(exportAssertive()).findByRole('button', { name: OWN_WORDS.replaceOffer }))
    await waitFor(() => expect(requests(fetch, 'POST /deployment/export')).toHaveLength(2))
    expect(requests(fetch, 'POST /deployment/export')[1].body).toEqual({ ...first, filename: 'field.tar.gz', replace: true })
  })

  it('a confirmation of an export taken up from GET /jobs lists its warnings and offers no Export Incomplete Bundle', async () => {
    const running = job('bundle_export_checking', 'e9')
    let current: JobView = running
    await show(view('default'), {
      'GET /jobs': () => Response.json({ jobs: [current] }),
      'GET /jobs/e9': () => Response.json(current),
      'GET /deployment/jobs/e9': json(fixture('deployment_detail', 'export_to_confirm')),
    })
    await within(exportPolite()).findByText(running.progress_text as string)
    current = job('bundle_export_to_confirm', 'e9')
    await emit('job.done')
    await exportSection().findByRole('list', { name: OWN_WORDS.warningsList })
    expect(exportSection().queryByRole('button', { name: WORDS.exportIncomplete })).toBeNull()
    expect(exportSection().queryByRole('checkbox', { name: WORDS.understandIncomplete })).toBeNull()
  })

  it('a job.progress event does not read an ended export\'s details again', async () => {
    const { fetch } = await show(view('default'), {
      'POST /deployment/export': () => Response.json(started('e1'), { status: 202 }),
      'GET /jobs/e1': () => Response.json(job('bundle_export_written', 'e1')),
      'GET /deployment/jobs/e1': json(fixture('deployment_detail', 'export_written')),
    })
    await ready()
    fireEvent.click(exportButton())
    await within(exportPolite()).findByText(fixture('deployment_detail', 'export_written').path as string)
    expect(requests(fetch, 'GET /deployment/jobs/e1')).toHaveLength(1)
    for (let i = 0; i < 3; i += 1) {
      await emit('job.progress')
      await act(async () => { await vi.advanceTimersByTimeAsync(300) })
    }
    expect(requests(fetch, 'GET /deployment/jobs/e1')).toHaveLength(1)
  })

  it('a page that cannot be read states its error and keeps a running export\'s progress and Cancel', async () => {
    const body = view('error')
    const running = job('bundle_export_checking', 'e9')
    serve(shell({
      'GET /deployment': json(body),
      'GET /jobs': json({ jobs: [running] }),
      'GET /jobs/e9': () => Response.json(running),
    }))
    await renderApp({ url: '/deployment' })
    expect(await within(main()).findByText(body.message as string)).toBeInTheDocument()
    await within(exportPolite()).findByText(running.progress_text as string)
    expect(within(exportPolite()).getByRole('button', { name: WORDS.cancel })).toBeInTheDocument()
  })
})
