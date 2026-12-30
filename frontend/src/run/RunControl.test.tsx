import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { CollisionView, JobView, RefusalView, RunStartResponse, RunStatusResponse, RunStopResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { axeViolations } from '../test/axe'
import { fixture, index } from '../test/fixtures'
import { renderWithData, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { NoticeRegion } from './NoticeRegion'
import { RunControl } from './RunControl'
import { page } from './context'
import { RunControlProvider } from './RunControlProvider'
import runCss from './run.css?raw'
import { OWN_WORDS, WORDS } from './words'

const RESTART = 'The server was restarted since this page was loaded. Reload the page to continue.'

const status = (name: string): RunStatusResponse => fixture('run_status', name)
const startAnswer = (name: string) => fixture('run_control', name) as RunStartResponse
const stopAnswer = (name: string) => fixture('run_control', name) as RunStopResponse
const job = (name: string) => fixture('jobs', name) as JobView

/** A run status whose controls are replaced (sentinels prove they are shown as sent). */
function withControls(name: string, controls: Partial<RunStatusResponse['controls']>): RunStatusResponse {
  const body = status(name)
  return { ...body, controls: { ...body.controls, ...controls } }
}

const json = (body: unknown, code = 200) => () => Response.json(body, { status: code })

function Harness() {
  return (
    <RunControlProvider>
      <RunControl />
      <NoticeRegion />
    </RunControlProvider>
  )
}

async function show(runStatus: RunStatusResponse, answers: Answers = {}) {
  return renderWithData(<Harness />, {
    seed: { runStatus },
    answers: { '/run/status': json(runStatus), ...answers },
  })
}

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

const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })
const assertive = () => screen.getByRole('alert')

describe('RunControl', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("the control shows Python's label and is disabled with Python's reason", async () => {
    const reason = 'SENTINEL reason Python decided\nsecond line'
    const { unmount } = await show(withControls('not_ready', {
      start: { available: false, label: 'SENTINEL Start', reason, recheck: false },
    }))
    const button = screen.getByRole('button', { name: 'SENTINEL Start' })
    expect(button).toBeDisabled()
    expect(button).toHaveAccessibleDescription(reason)
    expect(button.closest('[title]')?.getAttribute('title')).toBe(reason)
    unmount()

    // Available: enabled, with no reason.
    const { unmount: u2 } = await show(status('standby'))
    const start = screen.getByRole('button', { name: status('standby').controls.start.label })
    expect(start).toBeEnabled()
    expect(start).not.toHaveAccessibleDescription()
    u2()

    // A run Python lets stop: the Stop control, with its label.
    await show(withControls('running_batch', { stop: { available: true, label: 'SENTINEL Stop' } }))
    expect(screen.getByRole('button', { name: 'SENTINEL Stop' })).toBeEnabled()
    expect(screen.queryByRole('button', { name: status('running_batch').controls.start.label })).toBeNull()
  })

  it('every run status fixture: the control offers what Python makes available, with its reason', async () => {
    for (const name of index.run_status) {
      const body = status(name)
      const { unmount } = await show(body)
      const { start, stop } = body.controls
      if (stop.available) {
        expect(screen.getByRole('button', { name: stop.label }), name).toBeEnabled()
      } else {
        const button = screen.getByRole('button', { name: start.label })
        expect(button.hasAttribute('disabled'), name).toBe(!start.available)
        if (start.available || start.reason === null) expect(button, name).not.toHaveAccessibleDescription()
        else expect(document.getElementById(button.getAttribute('aria-describedby') as string)?.textContent, name).toBe(start.reason)
      }
      expect(screen.getAllByRole('button'), name).toHaveLength(1)
      unmount()
    }
  })

  it('Start posts and follows the job; its progress text is shown', async () => {
    const queued = startAnswer('start_job')
    const id = (queued.job as JobView).id
    const running = { ...job('running'), id, kind: 'start', progress_text: 'SENTINEL progress' }
    await show(status('standby'), {
      '/run/start': json(queued, 202),
      [`/jobs/${id}`]: json(running),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    await waitFor(() => expect(calls('/run/start')).toHaveLength(1))
    const init = calls('/run/start')[0]
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('same-origin')
    expect(init.body).toBeUndefined()           // a first press sends no body

    await emit('job.progress')
    await waitFor(() => expect(calls(`/jobs/${id}`).length).toBeGreaterThan(0))
    expect(await within(polite()).findByText('SENTINEL progress')).toBeInTheDocument()
  })

  it("a refusal is shown in the notice region with Python's title and sentence, assertively", async () => {
    const answer = startAnswer('start_refused_not_ready')
    const refusal: RefusalView = { ...(answer.refusal as RefusalView), title: 'SENTINEL title', message: 'SENTINEL line one\n- SENTINEL line two' }
    await show(status('standby'), { '/run/start': json({ ...answer, refusal }, 409) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    const region = assertive()
    expect(await within(region).findByText('SENTINEL title')).toBeInTheDocument()
    expect(within(region).getByText(/SENTINEL line one/)).toHaveTextContent('SENTINEL line one - SENTINEL line two')
    expect(within(polite()).queryByText('SENTINEL title')).toBeNull()
  })

  it("a collision opens the dialog with Python's sections, rows and button texts", async () => {
    const answer = startAnswer('start_collision')
    const base = answer.collision as CollisionView
    const collision: CollisionView = {
      ...base,
      outdir: '/SENTINEL/folder',
      found: ['SENTINELsub'],
      sections: base.sections.map((s, i) => ({ ...s, heading: `SENTINEL heading ${i}`, sentence: `SENTINEL sentence ${i}` })),
      settings_rows: ['SENTINEL row: 1 → 2'],
      archive_text: 'SENTINEL archive text',
      resume_text: 'SENTINEL resume text',
      cancel_text: 'SENTINEL cancel text',
    }
    await show(status('standby'), { '/run/start': json({ ...answer, collision }, 409) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    for (let i = 0; i < collision.sections.length; i++) {
      expect(within(dialog).getByText(`SENTINEL heading ${i}`)).toBeInTheDocument()
      expect(within(dialog).getByText(`SENTINEL sentence ${i}`)).toBeInTheDocument()
    }
    expect(within(dialog).getByText('SENTINEL row: 1 → 2')).toBeInTheDocument()   // verbatim, arrow as sent
    expect(within(dialog).getByText('/SENTINEL/folder')).toBeInTheDocument()
    expect(within(dialog).getByText('SENTINELsub/')).toBeInTheDocument()
    for (const text of ['SENTINEL archive text', 'SENTINEL resume text', 'SENTINEL cancel text']) {
      expect(within(dialog).getByText(text, { exact: false })).toBeInTheDocument()
    }
    for (const label of [WORDS.collisionCancel, WORDS.collisionResume, WORDS.collisionArchive]) {
      expect(within(dialog).getByRole('button', { name: label })).toBeEnabled()
    }
    expect(await axeViolations(dialog)).toEqual([])
  })

  it('Continue is offered only when Python says it can be', async () => {
    const offered = startAnswer('start_collision')
    const { unmount } = await show(status('standby'), { '/run/start': json(offered, 409) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    let dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    expect(within(dialog).getByRole('button', { name: WORDS.collisionResume })).toBeInTheDocument()
    unmount()

    for (const name of ['start_collision_no_record', 'start_collision_input_differs']) {
      const answer = startAnswer(name)
      expect((answer.collision as CollisionView).can_continue).toBe(false)
      const { unmount: u } = await show(status('standby'), { '/run/start': json(answer, 409) })
      await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
      dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
      expect(within(dialog).queryByRole('button', { name: WORDS.collisionResume })).toBeNull()
      expect(within(dialog).queryByText(WORDS.collisionResume)).toBeNull()
      expect(within(dialog).getByRole('button', { name: WORDS.collisionArchive })).toBeInTheDocument()
      u()
    }
  })

  it('a decision posts the folder the dialog showed', async () => {
    const answer = startAnswer('start_collision')
    const collision = answer.collision as CollisionView
    let first = true
    await show(status('standby'), {
      '/run/start': () => {
        if (first) {
          first = false
          return Response.json(answer, { status: 409 })
        }
        return Response.json(startAnswer('start_job'), { status: 202 })
      },
      [`/jobs/${(startAnswer('start_job').job as JobView).id}`]: json(job('queued')),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionArchive }))
    await waitFor(() => expect(calls('/run/start')).toHaveLength(2))
    const sent = calls('/run/start')[1]
    expect(sent.method).toBe('POST')
    expect(sent.credentials).toBe('same-origin')
    expect(JSON.parse(String(sent.body))).toEqual({ decision: 'archive', outdir: collision.outdir, key: collision.key })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it("a second collision answer replaces the dialog's description", async () => {
    const answer = startAnswer('start_collision')
    const changed = startAnswer('start_collision_changed')
    const second: CollisionView = { ...(changed.collision as CollisionView), outdir: '/SENTINEL/second', key: 'SENTINELkey' }
    const answers = [Response.json(answer, { status: 409 }), Response.json({ ...changed, collision: second }, { status: 409 })]
    await show(status('standby'), { '/run/start': () => answers.shift() ?? Response.json(changed, { status: 409 }) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    let dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    expect(within(dialog).getByText((answer.collision as CollisionView).outdir)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionResume }))
    dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    expect(await within(dialog).findByText('/SENTINEL/second')).toBeInTheDocument()
    expect(within(dialog).queryByText((answer.collision as CollisionView).outdir)).toBeNull()
    expect(within(dialog).getByText(second.notice as string)).toBeInTheDocument()
    // The next decision sends the new description's folder and key.
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionArchive }))
    await waitFor(() => expect(calls('/run/start')).toHaveLength(3))
    expect(JSON.parse(String(calls('/run/start')[2].body))).toEqual({ decision: 'archive', outdir: '/SENTINEL/second', key: 'SENTINELkey' })
  })

  it("Cancel in the collision dialog closes it, posts nothing, and says so in Dash's words", async () => {
    await show(status('standby'), { '/run/start': json(startAnswer('start_collision'), 409) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls('/run/start')).toHaveLength(1)
    expect(within(polite()).getByText(WORDS.cancelledTitle)).toBeInTheDocument()
    expect(within(polite()).getByText(WORDS.cancelledMessage)).toBeInTheDocument()
  })

  it("Stop asks for confirmation with Dash's words, then posts", async () => {
    const answer = stopAnswer('stop_job')
    await show(status('running_batch'), {
      '/run/stop': json(answer, 202),
      [`/jobs/${(answer.job as JobView).id}`]: json(job('running')),
    })
    await userEvent.click(screen.getByRole('button', { name: status('running_batch').controls.stop.label }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.stopTitle })
    expect(within(dialog).getByText(WORDS.stopQuestion)).toBeInTheDocument()
    expect(calls('/run/stop')).toHaveLength(0)
    expect(await axeViolations(dialog)).toEqual([])
    // Cancel changes nothing.
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.stopCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls('/run/stop')).toHaveLength(0)

    await userEvent.click(screen.getByRole('button', { name: status('running_batch').controls.stop.label }))
    const again = await screen.findByRole('dialog', { name: WORDS.stopTitle })
    await userEvent.click(within(again).getByRole('button', { name: WORDS.stopConfirm }))
    await waitFor(() => expect(calls('/run/stop')).toHaveLength(1))
    expect(calls('/run/stop')[0].method).toBe('POST')
    expect(calls('/run/stop')[0].credentials).toBe('same-origin')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await emit('job.progress')
    expect(await within(polite()).findByText(job('running').progress_text as string)).toBeInTheDocument()
  })

  it("a stop refusal is shown assertively with Python's title and sentence", async () => {
    const answer = stopAnswer('stop_refused_not_running')
    await show(status('running_batch'), { '/run/stop': json(answer, 409) })
    await userEvent.click(screen.getByRole('button', { name: status('running_batch').controls.stop.label }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.stopTitle })
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.stopConfirm }))
    const refusal = answer.refusal as RefusalView
    expect(await within(assertive()).findByText(refusal.title)).toBeInTheDocument()
    expect(within(assertive()).getByText(refusal.message)).toBeInTheDocument()
  })

  it('job.done refetches the job and the run status; the outcome sentence is shown', async () => {
    const queued = startAnswer('start_job')
    const id = (queued.job as JobView).id
    let ended = false
    await show(status('standby'), {
      '/run/start': json(queued, 202),
      '/run/status': () => Response.json(ended ? status('running_batch') : status('starting')),
      [`/jobs/${id}`]: () => Response.json(ended
        ? { ...job('done'), id, outcome_text: 'SENTINEL outcome' }
        : { ...job('running'), id, kind: 'start', progress_text: 'SENTINEL progress' }),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    await emit('job.progress')
    expect(await within(polite()).findByText('SENTINEL progress')).toBeInTheDocument()
    const jobsBefore = calls(`/jobs/${id}`).length
    const statusBefore = calls('/run/status').length
    ended = true
    await emit('job.done')
    await waitFor(() => expect(calls(`/jobs/${id}`).length).toBeGreaterThan(jobsBefore))
    await waitFor(() => expect(calls('/run/status').length).toBeGreaterThan(statusBefore))
    expect(await within(polite()).findByText('SENTINEL outcome')).toBeInTheDocument()
    expect(within(polite()).queryByText('SENTINEL progress')).toBeNull()
  })

  it("a job the server no longer keeps shows the server's sentence, not its last text", async () => {
    // After a restart, or once the job is pruned, GET /jobs/{id} answers 404
    // with a sentence; the job's last progress text is no longer true.
    const queued = startAnswer('start_job')
    const id = (queued.job as JobView).id
    let gone = false
    await show(status('standby'), {
      '/run/start': json(queued, 202),
      [`/jobs/${id}`]: () => (gone
        ? Response.json({ detail: 'SENTINEL no such job' }, { status: 404 })
        : Response.json({ ...job('running'), id, kind: 'start', progress_text: 'SENTINEL progress' })),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    await emit('job.progress')
    expect(await within(polite()).findByText('SENTINEL progress')).toBeInTheDocument()
    gone = true
    await emit('job.progress')
    expect(await within(polite()).findByText('SENTINEL no such job')).toBeInTheDocument()
    expect(within(polite()).queryByText('SENTINEL progress')).toBeNull()
    expect(screen.queryByText(/Not current/)).toBeNull()
  })

  it("a failed job's outcome is announced assertively", async () => {
    const queued = startAnswer('start_job')
    const id = (queued.job as JobView).id
    await show(status('standby'), {
      '/run/start': json(queued, 202),
      [`/jobs/${id}`]: json({ ...job('failed'), id, outcome_text: 'SENTINEL failure' }),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    await emit('job.done')
    expect(await within(assertive()).findByText('SENTINEL failure')).toBeInTheDocument()
  })

  it('a 403 shows the restart sentence and a Reload button', async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    await show(status('standby'), { '/run/start': json({ detail: RESTART }, 403) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    const region = assertive()
    expect(await within(region).findByText(RESTART)).toBeInTheDocument()
    await userEvent.click(within(region).getByRole('button', { name: OWN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('an answer that is neither a decision nor a refusal says the request could not be completed', async () => {
    await show(status('standby'), { '/run/start': () => new Response('boom', { status: 500 }) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    expect(await within(assertive()).findByText(OWN_WORDS.requestFailed)).toBeInTheDocument()
  })

  it('a button that sent a request is disabled until the answer', async () => {
    let release: (r: Response) => void = () => {}
    const held = () => new Promise<Response>((resolve) => { release = resolve })
    await show(status('standby'), { '/run/start': held })
    const start = screen.getByRole('button', { name: 'Start Analysis' })
    await userEvent.click(start)
    await waitFor(() => expect(start).toBeDisabled())
    await act(async () => { release(Response.json(startAnswer('start_collision'), { status: 409 })) })
    const dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    await waitFor(() => expect(start).toBeEnabled())

    // A decision in flight disables every button of the dialog.
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionArchive }))
    for (const label of [WORDS.collisionCancel, WORDS.collisionResume, WORDS.collisionArchive]) {
      await waitFor(() => expect(within(dialog).getByRole('button', { name: label })).toBeDisabled())
    }
    await act(async () => { release(Response.json(startAnswer('start_refused_in_progress'), { status: 409 })) })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('the Stop confirmation is disabled while its request is in flight', async () => {
    let release: (r: Response) => void = () => {}
    await show(status('running_batch'), { '/run/stop': () => new Promise<Response>((resolve) => { release = resolve }) })
    await userEvent.click(screen.getByRole('button', { name: status('running_batch').controls.stop.label }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.stopTitle })
    const confirm = within(dialog).getByRole('button', { name: WORDS.stopConfirm })
    await userEvent.click(confirm)
    await waitFor(() => expect(confirm).toBeDisabled())
    expect(within(dialog).getByRole('button', { name: WORDS.stopCancel })).toBeDisabled()
    await act(async () => { release(Response.json(stopAnswer('stop_refused_in_progress'), { status: 409 })) })
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('while the run status is not current the control waits and says why', async () => {
    const body = status('standby')
    const { client } = await show(body, { '/run/status': () => new Response('down', { status: 503 }) })
    // A refetch that fails leaves the last answer on screen, marked not current.
    await act(async () => {
      await client.refetchQueries({ queryKey: ['run', 'status'] }).catch(() => {})
      await vi.advanceTimersByTimeAsync(10_000)
    })
    const start = screen.getByRole('button', { name: body.controls.start.label })
    await waitFor(() => expect(start).toBeDisabled())
    expect(start).toHaveAccessibleDescription(OWN_WORDS.staleReason)
  })

  it('shows the error text when no run status was ever received', async () => {
    await renderWithData(<Harness />, { answers: { '/run/status': () => new Response('down', { status: 503 }) } })
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    expect(await screen.findByText(OWN_WORDS.controlError)).toBeInTheDocument()
  })
})


// The final fix wave of plan 4a (F-I1, F-I2, F-M1 to F-M5).
describe('RunControl, final fix wave', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('F-I1: a job that ends before the start answer arrives still shows its outcome', async () => {
    // The job's events can arrive before the 202 is handled. The page then
    // holds only the 202's queued record, which nothing would read again.
    const queued = startAnswer('start_job')
    const id = (queued.job as JobView).id
    let release: (r: Response) => void = () => {}
    await show(status('standby'), {
      '/run/start': () => new Promise<Response>((resolve) => { release = resolve }),
      [`/jobs/${id}`]: json({ ...job('failed'), id, outcome_text: 'SENTINEL early failure' }),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    await waitFor(() => expect(calls('/run/start')).toHaveLength(1))
    await emit('job.progress')
    await emit('job.done')
    await act(async () => { release(Response.json(queued, { status: 202 })) })
    expect(await within(assertive()).findByText('SENTINEL early failure')).toBeInTheDocument()
  })

  it('F-I2: a refusal is removed when the run controls change from those it was shown under', async () => {
    let current = status('standby')
    const answer = startAnswer('start_refused_in_progress')
    const refusal = answer.refusal as RefusalView
    await show(current, { '/run/start': json(answer, 409), '/run/status': () => Response.json(current) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    expect(await within(assertive()).findByText(refusal.title)).toBeInTheDocument()
    // A run status with the same controls keeps it.
    const before = calls('/run/status').length
    await emit('run.status')
    await waitFor(() => expect(calls('/run/status').length).toBeGreaterThan(before))
    expect(within(assertive()).getByText(refusal.title)).toBeInTheDocument()
    // Other controls: the refusal no longer describes the state.
    current = status('starting')
    expect(current.controls).not.toEqual(status('standby').controls)
    await emit('run.status')
    await waitFor(() => expect(within(assertive()).queryByText(refusal.title)).toBeNull())
  })

  it('F-I2: hello and resync remove a request notice', async () => {
    for (const type of ['hello', 'resync']) {
      const answer = startAnswer('start_refused_not_ready')
      const refusal = answer.refusal as RefusalView
      const { unmount } = await show(status('standby'), { '/run/start': json(answer, 409) })
      await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
      expect(await within(assertive()).findByText(refusal.title)).toBeInTheDocument()
      await emit(type)
      await waitFor(() => expect(within(assertive()).queryByText(refusal.title), type).toBeNull())
      unmount()
      uninstallStreamFakes()
      installStreamFakes()
    }
  })

  it('F-M1: Reload is offered only where the server says a reload can help', async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    const loopback = 'SENTINEL loopback sentence.'
    const { unmount } = await show(status('standby'), {
      '/run/start': json({ detail: loopback, code: 'loopback', reload: false }, 403),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    expect(await within(assertive()).findByText(loopback)).toBeInTheDocument()
    expect(within(assertive()).queryByRole('button', { name: OWN_WORDS.reload })).toBeNull()
    unmount()

    await show(status('standby'), {
      '/run/start': json({ detail: RESTART, code: 'restart', reload: true }, 403),
    })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    expect(await within(assertive()).findByText(RESTART)).toBeInTheDocument()
    await userEvent.click(within(assertive()).getByRole('button', { name: OWN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it('F-M2: a collision described again is announced', async () => {
    const answer = startAnswer('start_collision')
    const changed = startAnswer('start_collision_changed')
    const second: CollisionView = { ...(changed.collision as CollisionView), notice: 'SENTINEL described again' }
    const answers = [Response.json(answer, { status: 409 }), Response.json({ ...changed, collision: second }, { status: 409 })]
    await show(status('standby'), { '/run/start': () => answers.shift() ?? Response.json(changed, { status: 409 }) })
    await userEvent.click(screen.getByRole('button', { name: 'Start Analysis' }))
    let dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    expect(within(dialog).queryByRole('alert')).toBeNull()
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.collisionArchive }))
    dialog = await screen.findByRole('dialog', { name: WORDS.collisionTitle })
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('SENTINEL described again')
  })

  it('F-M3: a write unanswered for 30 s ends in the failed notice', async () => {
    await show(status('standby'), {})
    vi.mocked(fetch).mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input) !== '/api/v1/run/start') return Response.json(status('standby'))
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
      })
    })
    const start = screen.getByRole('button', { name: 'Start Analysis' })
    await userEvent.click(start)
    await waitFor(() => expect(start).toBeDisabled())
    await act(async () => { await vi.advanceTimersByTimeAsync(29_000) })
    expect(within(assertive()).queryByText(OWN_WORDS.requestFailed)).toBeNull()
    await act(async () => { await vi.advanceTimersByTimeAsync(1_500) })
    expect(await within(assertive()).findByText(OWN_WORDS.requestFailed)).toBeInTheDocument()
    await waitFor(() => expect(start).toBeEnabled())
  })

  it('F-M4: the notice region scrolls beyond 30% of the viewport height', () => {
    const rule = /\.nm-run-notices\s*\{([^}]*)\}/.exec(runCss)?.[1] ?? ''
    expect(rule).toMatch(/max-height:\s*30vh/)
    expect(rule).toMatch(/overflow:\s*auto/)
  })

  it('F-M5: the Stop confirmation closes when the server no longer offers Stop', async () => {
    let current = status('running_batch')
    await show(current, { '/run/status': () => Response.json(current) })
    await userEvent.click(screen.getByRole('button', { name: current.controls.stop.label }))
    await screen.findByRole('dialog', { name: WORDS.stopTitle })
    current = status('standby')
    await emit('run.status')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(calls('/run/stop')).toHaveLength(0)
  })
})
