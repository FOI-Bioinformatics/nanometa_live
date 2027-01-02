import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  ConfigFoldersResponse, ExportDefaults, ExportRefusal, ExportStarted, ExportStatus, JobCancelRefusal, JobView,
} from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { OWN_WORDS as FOLDER_OWN_WORDS, WORDS as FOLDER_WORDS } from '../components/folderWords'
import { page } from '../run/context'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardExport } from './ExportDialog'
import { ExportFollowProvider } from './ExportFollowProvider'
import { OWN_WORDS, WORDS } from './words'

const defaults = (name = 'defaults') => fixture('exports', name) as ExportDefaults
const started = () => fixture('exports', 'started') as ExportStarted
const refusal = (name: string) => fixture('exports', name) as ExportRefusal
const exportStatus = (name: string) => fixture('exports', name) as ExportStatus
const job = (name: string) => fixture('jobs', name) as JobView

const json = (body: unknown, code = 200) => () => Response.json(body, { status: code })

/** The calls of the stubbed fetch to `path` under /api/v1, with their init. */
const calls = (path: string) => vi.mocked(fetch).mock.calls
  .filter((c) => String(c[0]) === `/api/v1${path}`)
  .map((c) => (c[1] ?? {}) as RequestInit)

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

async function show(answers: Answers = {}) {
  return renderWithData(<DashboardExport />, {
    answers: { '/exports/defaults': json(defaults()), ...answers },
  })
}

async function openDialog() {
  await userEvent.click(screen.getByRole('button', { name: WORDS.exportResults }))
  return screen.findByRole('dialog', { name: WORDS.exportResults })
}

const folderBox = (dialog: HTMLElement) => within(dialog).getByLabelText(WORDS.outputDirectory)
const generate = (dialog: HTMLElement) => within(dialog).getByRole('button', { name: WORDS.generateReport })

describe('DashboardExport', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('Export Results opens a dialog with the default folder and raw files on', async () => {
    await show({ '/exports/defaults': json({ ...defaults(), folder: '/SENTINEL results/reports' }) })
    // Nothing is asked before the dialog opens.
    expect(calls('/exports/defaults')).toHaveLength(0)
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue('/SENTINEL results/reports'))
    expect(calls('/exports/defaults')).toHaveLength(1)
    expect(folderBox(dialog)).toHaveAttribute('placeholder', WORDS.outputPlaceholder)
    expect(within(dialog).getByRole('checkbox', { name: WORDS.includeRaw })).toBeChecked()
    expect(generate(dialog)).toBeEnabled()
    expect(await axeViolations(dialog)).toEqual([])
    // Cancel before any export closes the dialog.
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.exportCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it("Generate posts the folder and follows the job's progress text", async () => {
    const answer = started()
    let current: JobView = { ...job('export_running'), progress_text: 'SENTINEL stage (10%)' }
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: () => Response.json(current),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    fireEvent.change(folderBox(dialog), { target: { value: '/SENTINEL typed' } })
    await userEvent.click(within(dialog).getByRole('checkbox', { name: WORDS.includeRaw }))
    await userEvent.click(generate(dialog))
    await waitFor(() => expect(calls('/exports')).toHaveLength(1))
    const init = calls('/exports')[0]
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('same-origin')
    expect(JSON.parse(String(init.body))).toEqual({ folder: '/SENTINEL typed', include_raw: false })
    // The job is read again after its 202 is handled (its events may come first).
    await waitFor(() => expect(calls(`/jobs/${answer.job.id}`).length).toBeGreaterThan(0))
    expect(await within(dialog).findByText('SENTINEL stage (10%)')).toBeInTheDocument()

    current = { ...current, progress_text: 'SENTINEL later stage (60%)' }
    await emit('job.progress')
    expect(await within(dialog).findByText('SENTINEL later stage (60%)')).toBeInTheDocument()
    expect(await axeViolations(dialog)).toEqual([])
  })

  it('a done export states the folder and offers report.html', async () => {
    const answer = started()
    let current: JobView = job('export_running')
    // The job's own outcome names no folder; the dialog must not show it.
    const ended: JobView = { ...job('export_done'), outcome_text: 'SENTINEL job outcome' }
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: () => Response.json(current),
      [`/exports/${answer.export_id}`]: json(exportStatus('status_done')),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    // The export's status is not asked while the job runs.
    expect(calls(`/exports/${answer.export_id}`)).toHaveLength(0)

    current = ended
    await emit('job.done')
    const sentence = exportStatus('status_done').sentence
    expect(await within(dialog).findByText(sentence)).toBeInTheDocument()
    // The D11 sentence: the downloaded copy's links work from the folder.
    expect(sentence).toMatch(/^The report was written to .+ Links to the pipeline reports and raw files work from the report in /)
    expect(within(dialog).queryByText('SENTINEL job outcome')).toBeNull()
    const link = within(dialog).getByRole('link', { name: OWN_WORDS.downloadReport })
    expect(link).toHaveAttribute('href', `/api/v1/exports/${answer.export_id}/report.html`)
    // WebKit on Linux saves an HTML attachment only from a link marked download.
    expect(link).toHaveAttribute('download')
    // Another export can be generated; the dialog now closes with Close.
    expect(generate(dialog)).toBeEnabled()
    expect(within(dialog).getByRole('button', { name: WORDS.exportClose })).toBeInTheDocument()
    expect(await axeViolations(dialog)).toEqual([])
  })

  it('a done export without a report file offers no download', async () => {
    const answer = started()
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: json(job('export_failed_disk_full')),
      [`/exports/${answer.export_id}`]: json(exportStatus('status_failed_disk_full')),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    const sentence = exportStatus('status_failed_disk_full').sentence
    // A failed export is announced assertively.
    expect(await within(within(dialog).getByRole('alert')).findByText(sentence)).toBeInTheDocument()
    expect(within(dialog).queryByRole('link', { name: OWN_WORDS.downloadReport })).toBeNull()
  })

  it('Cancel posts the cancel and the dialog states the cancelled outcome', async () => {
    const answer = started()
    let current: JobView = job('export_running')
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: () => Response.json(current),
      [`/jobs/${answer.job.id}/cancel`]: () => Response.json(current, { status: 202 }),
      [`/exports/${answer.export_id}`]: json({ ...exportStatus('status_cancelled'), sentence: 'SENTINEL cancelled' }),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)

    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.exportCancel }))
    await waitFor(() => expect(calls(`/jobs/${answer.job.id}/cancel`)).toHaveLength(1))
    expect(calls(`/jobs/${answer.job.id}/cancel`)[0].method).toBe('POST')
    // The dialog stays open: the cancel is cooperative and its outcome follows.
    expect(screen.getByRole('dialog', { name: WORDS.exportResults })).toBe(dialog)

    current = job('export_cancelled')
    await emit('job.done')
    expect(await within(dialog).findByText('SENTINEL cancelled')).toBeInTheDocument()
    expect(within(dialog).queryByRole('link', { name: OWN_WORDS.downloadReport })).toBeNull()
  })

  it("a refused cancel states the server's sentence", async () => {
    const answer = started()
    const refused = fixture('jobs', 'cancel_refused_ended') as JobCancelRefusal
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: json(job('export_running')),
      [`/jobs/${answer.job.id}/cancel`]: json({ ...refused, detail: 'SENTINEL nothing to cancel' }, 409),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.exportCancel }))
    expect(await within(dialog).findByText('SENTINEL nothing to cancel')).toBeInTheDocument()
  })

  it('a 409 refusal is stated in the dialog with its title; a 403 offers Reload only when reload is true', async () => {
    let answer: () => Response = json({ ...refusal('refusal_folder_not_writable'), title: 'SENTINEL title', detail: 'SENTINEL detail' }, 409)
    await show({ '/exports': () => answer() })
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => undefined)
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    const alert = within(dialog).getByRole('alert')
    expect(await within(alert).findByText('SENTINEL title')).toBeInTheDocument()
    expect(within(alert).getByText('SENTINEL detail')).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: OWN_WORDS.exportReload })).toBeNull()

    // A token of an earlier process: the guard says a reload can help.
    answer = json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, 403)
    await userEvent.click(generate(dialog))
    expect(await within(alert).findByText('SENTINEL restart')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: OWN_WORDS.exportReload }))
    expect(reload).toHaveBeenCalledTimes(1)

    // A page on another computer: a reload cannot help, so none is offered.
    answer = json({ detail: 'SENTINEL loopback', code: 'loopback', reload: false }, 403)
    await userEvent.click(generate(dialog))
    expect(await within(alert).findByText('SENTINEL loopback')).toBeInTheDocument()
    expect(within(dialog).queryByRole('button', { name: OWN_WORDS.exportReload })).toBeNull()
  })

  it('Browse opens the folder dialog and its choice fills the folder', async () => {
    const listing: ConfigFoldersResponse = {
      path: '/SENTINEL chosen', parent: '/', folders: [], more: null, error: null, files: [],
    }
    await show({
      [`/config/folders?path=${encodeURIComponent(defaults().folder)}`]: json({ ...listing, path: defaults().folder }),
      '/config/folders?path=%2FSENTINEL+chosen': json(listing),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.browse }))
    const folders = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    // The listing starts at the folder in the box; no configuration field is named.
    const box = within(folders).getByLabelText(FOLDER_OWN_WORDS.folderPath)
    await waitFor(() => expect(box).toHaveValue(defaults().folder))
    fireEvent.change(box, { target: { value: '/SENTINEL chosen' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    await within(folders).findByText(FOLDER_WORDS.folderEmpty)
    await waitFor(() => expect(within(folders).getByRole('button', { name: FOLDER_WORDS.folderSelect })).toBeEnabled())
    await userEvent.click(within(folders).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: FOLDER_WORDS.folderTitle })).toBeNull())
    expect(folderBox(screen.getByRole('dialog', { name: WORDS.exportResults }))).toHaveValue('/SENTINEL chosen')
  })

  it('Escape in the folder browser closes the browser alone and the focus returns to Browse', async () => {
    const listing: ConfigFoldersResponse = {
      path: defaults().folder, parent: '/', folders: [], more: null, error: null, files: [],
    }
    await show({ [`/config/folders?path=${encodeURIComponent(defaults().folder)}`]: json(listing) })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.browse }))
    const folders = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    const box = within(folders).getByLabelText(FOLDER_OWN_WORDS.folderPath)
    await waitFor(() => expect(box).toHaveValue(defaults().folder))
    box.focus()
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog', { name: FOLDER_WORDS.folderTitle })).toBeNull())
    // The export dialog stays open, its folder as it was, and holds the focus again.
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000) })
    const still = screen.getByRole('dialog', { name: WORDS.exportResults })
    expect(folderBox(still)).toHaveValue(defaults().folder)
    expect(within(still).getByRole('button', { name: WORDS.browse })).toHaveFocus()
  })

  it('Generate is disabled while a request or a job is pending', async () => {
    const answer = started()
    let release: (r: Response) => void = () => undefined
    let current: JobView = job('export_running')
    await show({
      '/exports': () => new Promise<Response>((resolve) => { release = resolve }),
      [`/jobs/${answer.job.id}`]: () => Response.json(current),
      [`/exports/${answer.export_id}`]: json(exportStatus('status_done')),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(generate(dialog)).toBeEnabled())
    await userEvent.click(generate(dialog))
    // The request is unanswered: Generate waits.
    await waitFor(() => expect(generate(dialog)).toBeDisabled())
    await act(async () => {
      release(Response.json(answer, { status: 202 }))
      await vi.advanceTimersByTimeAsync(0)
    })
    // The job runs: Generate still waits.
    await within(dialog).findByText(job('export_running').progress_text as string)
    expect(generate(dialog)).toBeDisabled()
    current = job('export_done')
    await emit('job.done')
    await within(dialog).findByText(exportStatus('status_done').sentence)
    expect(generate(dialog)).toBeEnabled()
  })

  it('a write unanswered for 30 s is abandoned as failed', async () => {
    await show()
    const original = vi.mocked(fetch).getMockImplementation()
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) !== '/api/v1/exports') return (original as typeof fetch)(input, init)
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
      })
    })
    const dialog = await openDialog()
    await waitFor(() => expect(generate(dialog)).toBeEnabled())
    await userEvent.click(generate(dialog))
    await waitFor(() => expect(generate(dialog)).toBeDisabled())
    await act(async () => { await vi.advanceTimersByTimeAsync(29_000) })
    expect(within(within(dialog).getByRole('alert')).queryByText(OWN_WORDS.exportRequestFailed)).toBeNull()
    await act(async () => { await vi.advanceTimersByTimeAsync(1_500) })
    expect(await within(within(dialog).getByRole('alert')).findByText(OWN_WORDS.exportRequestFailed)).toBeInTheDocument()
    await waitFor(() => expect(generate(dialog)).toBeEnabled())
  })

  it('a defaults route that refuses this page states its sentence', async () => {
    await show({ '/exports/defaults': json({ detail: 'SENTINEL this machine only' }, 403) })
    const dialog = await openDialog()
    expect(await within(dialog).findByText('SENTINEL this machine only')).toBeInTheDocument()
  })
})

/** A page that can leave the Dashboard and come back: the follow is held above it, as in the shell. */
function Navigable() {
  const [here, setHere] = useState(true)
  return (
    <ExportFollowProvider>
      <button type="button" onClick={() => setHere((h) => !h)}>SENTINEL navigate</button>
      {here && <DashboardExport />}
    </ExportFollowProvider>
  )
}

const closeButton = (dialog: HTMLElement) => within(dialog).getByRole('button', { name: WORDS.exportClose })

describe('DashboardExport, final fix wave of plan 4c', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('a running export offers Close beside Cancel; Close leaves it running and reopening shows it again', async () => {
    const answer = started()
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: json(job('export_running')),
    })
    let dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    expect(within(dialog).getByRole('button', { name: WORDS.exportCancel })).toBeEnabled()
    await userEvent.click(closeButton(dialog))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    // Closing is not cancelling.
    expect(calls(`/jobs/${answer.job.id}/cancel`)).toHaveLength(0)

    dialog = await openDialog()
    expect(await within(dialog).findByText(job('export_running').progress_text as string)).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: WORDS.exportCancel })).toBeEnabled()
    expect(generate(dialog)).toBeDisabled()
  })

  it('an export that ends while the dialog is closed states its outcome when it is opened again', async () => {
    const answer = started()
    let current: JobView = job('export_running')
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: () => Response.json(current),
      [`/exports/${answer.export_id}`]: json(exportStatus('status_failed_disk_full')),
    })
    let dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    await userEvent.click(closeButton(dialog))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())

    current = job('export_failed_disk_full')
    await emit('job.done')
    dialog = await openDialog()
    const sentence = exportStatus('status_failed_disk_full').sentence
    expect(await within(within(dialog).getByRole('alert')).findByText(sentence)).toBeInTheDocument()

    // Once stated, closing and opening again lets it go.
    await userEvent.click(closeButton(dialog))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    expect(within(dialog).queryByText(sentence)).toBeNull()
    expect(within(dialog).getByRole('button', { name: WORDS.exportCancel })).toBeInTheDocument()
  })

  it('a navigation away and back keeps the running export, with its progress and Cancel', async () => {
    const answer = started()
    await renderWithData(<Navigable />, {
      answers: {
        '/exports/defaults': json(defaults()),
        '/exports': json(answer, 202),
        [`/jobs/${answer.job.id}`]: json(job('export_running')),
      },
    })
    let dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    await userEvent.click(closeButton(dialog))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'SENTINEL navigate' }))
    expect(screen.queryByRole('button', { name: WORDS.exportResults })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'SENTINEL navigate' }))

    dialog = await openDialog()
    expect(await within(dialog).findByText(job('export_running').progress_text as string)).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: WORDS.exportCancel })).toBeEnabled()
  })

  it('a reload finds the running export in the defaults and follows it, Cancel included', async () => {
    const running = fixture('exports', 'defaults_running') as ExportDefaults
    const id = running.running?.job_id as string
    await show({
      '/exports/defaults': json(running),
      [`/jobs/${id}`]: json({ ...job('export_running'), progress_text: 'SENTINEL found (30%)' }),
      [`/jobs/${id}/cancel`]: json(job('export_running'), 202),
    })
    const dialog = await openDialog()
    expect(await within(dialog).findByText('SENTINEL found (30%)')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.exportCancel }))
    await waitFor(() => expect(calls(`/jobs/${id}/cancel`)).toHaveLength(1))
  })

  it('a busy refusal makes the dialog follow the running export', async () => {
    const running = fixture('exports', 'defaults_running') as ExportDefaults
    const id = running.running?.job_id as string
    let current: ExportDefaults = defaults()
    await show({
      '/exports/defaults': () => Response.json(current),
      '/exports': json(refusal('refusal_busy'), 409),
      [`/jobs/${id}`]: json({ ...job('export_running'), progress_text: 'SENTINEL other tab (40%)' }),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    // Another tab started an export meanwhile.
    current = running
    await userEvent.click(generate(dialog))
    expect(await within(dialog).findByText(refusal('refusal_busy').detail)).toBeInTheDocument()
    expect(refusal('refusal_busy').detail).not.toMatch(/cancel it/)
    expect(await within(dialog).findByText('SENTINEL other tab (40%)')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: WORDS.exportCancel })).toBeEnabled()
  })

  it('an export lost to a server restart states that its outcome is unknown', async () => {
    const answer = started()
    let jobAnswer: () => Response = json(job('export_running'))
    const unknown = 'SENTINEL outcome unknown after a restart.'
    await show({
      '/exports': json(answer, 202),
      [`/jobs/${answer.job.id}`]: () => jobAnswer(),
      [`/exports/${answer.export_id}`]: json({ detail: unknown }, 404),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(folderBox(dialog)).toHaveValue(defaults().folder))
    await userEvent.click(generate(dialog))
    await within(dialog).findByText(job('export_running').progress_text as string)
    // The server restarted: the job is no longer known.
    jobAnswer = json({ detail: 'SENTINEL unknown job' }, 404)
    await emit('job.done')
    expect(await within(within(dialog).getByRole('alert')).findByText(unknown)).toBeInTheDocument()
    expect(within(dialog).queryByRole('link', { name: OWN_WORDS.downloadReport })).toBeNull()
    expect(generate(dialog)).toBeEnabled()
  })

  it('job.done that arrives before the 202 is handled still ends in the outcome', async () => {
    const answer = started()
    let release: (r: Response) => void = () => undefined
    await show({
      '/exports': () => new Promise<Response>((resolve) => { release = resolve }),
      [`/jobs/${answer.job.id}`]: json(job('export_done')),
      [`/exports/${answer.export_id}`]: json(exportStatus('status_done')),
    })
    const dialog = await openDialog()
    await waitFor(() => expect(generate(dialog)).toBeEnabled())
    await userEvent.click(generate(dialog))
    await waitFor(() => expect(calls('/exports')).toHaveLength(1))
    // The export ended before its 202 reached the page.
    await emit('job.done')
    await act(async () => {
      release(Response.json(answer, { status: 202 }))
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(await within(dialog).findByText(exportStatus('status_done').sentence)).toBeInTheDocument()
    expect(within(dialog).getByRole('link', { name: OWN_WORDS.downloadReport })).toBeInTheDocument()
  })
})
