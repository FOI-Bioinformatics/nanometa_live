import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { keys } from '../api/queries'
import { COALESCE_MS } from '../api/refresh'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { held, json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS } from './words'

const POST = 'POST /alerts/acknowledge'
const ROUTE = '/alerts/100001/report'

/** What the server holds: the panel, the verdict's line and the report of the critical card. */
function server(extra: Routes = {}) {
  const now = {
    alerts: fixture('alerts', 'mixed_tiers'),
    verdict: fixture('verdict', 'action_required'),
    report: fixture('pathogen_report', 'alert_one_sample'),
  }
  const fetch = serve({
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': () => Response.json(now.verdict),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': () => Response.json(now.alerts),
    [`GET ${ROUTE}`]: () => Response.json(now.report),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /run/notices': json(fixture('notices', 'none_computed')),
    'GET /dashboard': json(fixture('dashboard', 'all_samples')),
    'GET /dashboard/samples': json(fixture('dashboard_samples', 'every_status')),
    'GET /organisms': json(fixture('organisms', 'watched_detected_and_not')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  })
  /** What the server holds once the alerts were acknowledged. */
  const record = () => {
    now.alerts = fixture('alerts', 'acknowledged')
    now.verdict = fixture('verdict', 'action_required_acknowledged')
    now.report = fixture('pathogen_report', 'alert_acknowledged')
  }
  return { now, fetch, record }
}

const main = () => screen.getByRole('main')
const card = (name: string) => within(main()).getByRole('listitem', { name: new RegExp(`^${name}`) })
const CRITICAL = 'Francisella tularensis'
const HIGH = 'Burkholderia mallei'
const WATCHED = 'Escherichia coli'
const button = (name: string) => within(card(name)).queryByRole('button', { name: /^Acknowledge/ })
const polite = () => screen.getByRole('status', { name: OWN_WORDS.acknowledgeNotices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.acknowledgeNotices })

async function dashboard(url = '/') {
  const result = await renderApp({ url })
  await within(main()).findByRole('listitem', { name: new RegExp(`^${CRITICAL}`) })
  return result
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

describe('Acknowledgement', () => {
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

  it('a critical and a high-risk card offer Acknowledge; a watched card does not', async () => {
    server()
    await dashboard()
    for (const name of [CRITICAL, HIGH]) {
      expect(button(name)).toBeEnabled()
      // Thirty cards carry the same label: the organism is its description.
      expect(button(name)).toHaveAccessibleDescription(new RegExp(`^${name}`))
    }
    expect(button(WATCHED)).toBeNull()
    expect(await axeViolations(main())).toEqual([])
  })

  it('an acknowledged card keeps its tone and states the time and reads', async () => {
    const { now } = server()
    await dashboard()
    const before = { tone: card(HIGH).getAttribute('data-tone'), style: card(HIGH).getAttribute('style'),
      order: within(main()).getAllByRole('listitem').map((li) => li.getAttribute('data-tone')) }
    now.alerts = fixture('alerts', 'more_reads_since')
    await emit('alerts.acknowledged')
    const text = await within(card(CRITICAL)).findByText('Acknowledged 14:32 at 5,400 reads')
    expect(button(CRITICAL)).toBeNull()
    expect(within(card(CRITICAL)).getByRole('button', { name: 'View Report' })).toBeInTheDocument()
    // More reads since: both numbers, and a second acknowledgement is offered.
    expect(card(HIGH)).toHaveTextContent('Acknowledged 14:32 at 640 reads; now 800')
    expect(button(HIGH)).toHaveTextContent('Acknowledge again')
    expect({ tone: card(HIGH).getAttribute('data-tone'), style: card(HIGH).getAttribute('style'),
      order: within(main()).getAllByRole('listitem').map((li) => li.getAttribute('data-tone')) }).toEqual(before)
    // The text takes the card's plain colour: it carries no tone of its own.
    expect(text.getAttribute('style')).toBeNull()
    expect(text.getAttribute('data-tone')).toBeNull()
  })

  it('a card has at most one element more for each of the text and the button', async () => {
    const { now } = server()
    await dashboard()
    const bare = card(WATCHED).querySelectorAll('*').length
    now.alerts = fixture('alerts', 'mixed_tiers')
    const size = () => card(HIGH).querySelectorAll('*').length
    const offered = size()
    now.alerts = fixture('alerts', 'more_reads_since')
    await emit('alerts.acknowledged')
    await waitFor(() => expect(button(HIGH)).toHaveTextContent('Acknowledge again'))
    expect(size()).toBe(offered + 1)
    expect(card(WATCHED).querySelectorAll('*').length).toBe(bare)
    expect((button(HIGH) as HTMLElement).children).toHaveLength(0)
  })

  it('the button waits for the answer and the text comes from the server', async () => {
    const answer = held(() => Response.json(fixture('acknowledge_changed', 'recorded')))
    const { fetch, record, now } = server({ [POST]: answer.handler })
    await dashboard()
    const pressed = button(CRITICAL) as HTMLElement
    await userEvent.click(pressed)
    expect(pressed).toBeDisabled()
    // One write at a time: the other cards wait as well.
    expect(button(HIGH)).toBeDisabled()
    expect(card(CRITICAL)).not.toHaveTextContent('Acknowledged')
    expect(polite()).toBeEmptyDOMElement()
    // The folder of the answer the card was drawn from, its entry as received and its reads.
    const shown = now.alerts.panel.cards[0]
    expect(requests(fetch, POST).map((r) => r.body)).toEqual([
      { results_dir: now.alerts.results_dir, entry: shown.entry, reads: shown.reads }])
    expect(shown.entry).toEqual({ taxid: 100001, db_taxid: null })

    // The page reads the alerts and the verdict again; until they are in, the button waits.
    const alertsRead = requests(fetch, 'GET /alerts').length
    const verdictRead = requests(fetch, 'GET /verdict').length
    const enabled: string[] = []
    const watch = new MutationObserver(() => {
      const b = button(CRITICAL) as HTMLButtonElement | null
      if (b !== null && !b.disabled) enabled.push(b.textContent)
    })
    watch.observe(document.body, { subtree: true, childList: true, attributes: true })
    record()
    await act(async () => answer.release())
    await within(card(CRITICAL)).findByText('Acknowledged 14:32 at 5,400 reads')
    await waitFor(() => expect(button(CRITICAL)).toBeNull())
    watch.disconnect()
    expect(enabled).toEqual([])
    expect(requests(fetch, 'GET /alerts').length).toBeGreaterThan(alertsRead)
    expect(requests(fetch, 'GET /verdict').length).toBeGreaterThan(verdictRead)
    // The answer's sentence, announced once, politely, and not in green.
    expect(polite()).toHaveTextContent('Acknowledged Francisella tularensis at 5,400 reads.')
    expect(screen.getAllByText('Acknowledged Francisella tularensis at 5,400 reads.')).toHaveLength(1)
    expect(polite().innerHTML).not.toContain('--nm-tone-ok')
    expect(assertive()).toBeEmptyDOMElement()
  })

  it('the request names the folder the card was drawn from, also when the page is not current', async () => {
    const { fetch, now } = server({ [POST]: json(fixture('acknowledge_refusal', 'folder_changed'), 409) })
    const { client } = await dashboard()
    const drawnFrom = now.alerts.results_dir
    // The session moved to another folder and the page could not read the alerts again.
    now.verdict = { ...now.verdict, results_dir: '/results/other' }
    await act(async () => {
      client.getQueryCache().find({ queryKey: keys.alerts })!.setState({ status: 'error', error: new Error('lost') })
    })
    expect(await within(main()).findAllByText('Not current', { exact: false })).not.toHaveLength(0)
    await userEvent.click(button(CRITICAL) as HTMLElement)
    expect((requests(fetch, POST)[0].body as { results_dir: string }).results_dir).toBe(drawnFrom)
    expect(await within(assertive()).findByText(fixture('acknowledge_refusal', 'folder_changed').detail)).toBeInTheDocument()
  })

  it('a refusal is announced and the card stays unacknowledged', async () => {
    const refusal = fixture('acknowledge_refusal', 'not_recorded')
    let answer = () => Response.json(refusal, { status: 409 })
    const { fetch } = server({ [POST]: () => answer() })
    await dashboard()

    // 409: the server's title and sentence.
    await userEvent.click(button(CRITICAL) as HTMLElement)
    expect(await within(assertive()).findByText(refusal.detail)).toBeInTheDocument()
    expect(within(assertive()).getByText(refusal.title)).toBeInTheDocument()
    expect(polite()).toBeEmptyDOMElement()
    await waitFor(() => expect(button(CRITICAL)).toBeEnabled())
    expect(card(CRITICAL)).not.toHaveTextContent('Acknowledged')

    // 403: the guard's sentence, and Reload only when the server says it can help.
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    answer = () => Response.json({ detail: 'This page has no permission.', code: 'token', reload: true }, { status: 403 })
    await userEvent.click(button(CRITICAL) as HTMLElement)
    expect(await within(assertive()).findByText('This page has no permission.')).toBeInTheDocument()
    expect(screen.queryByText(refusal.detail)).toBeNull()
    await userEvent.click(within(assertive()).getByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledTimes(1)
    answer = () => Response.json({ detail: 'Only this machine.', code: 'loopback', reload: false }, { status: 403 })
    await waitFor(() => expect(button(CRITICAL)).toBeEnabled())
    await userEvent.click(button(CRITICAL) as HTMLElement)
    expect(await within(assertive()).findByText('Only this machine.')).toBeInTheDocument()
    expect(within(assertive()).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()
    expect(card(CRITICAL)).not.toHaveTextContent('Acknowledged')

    // The notice is closed by its control; nothing was sent again by itself.
    await userEvent.click(within(assertive()).getByRole('button', { name: RUN_WORDS.dismiss }))
    expect(assertive()).toBeEmptyDOMElement()
    expect(requests(fetch, POST)).toHaveLength(3)
  })

  it('a request without an answer within 30 s is stated as not completed, and the alerts are read again', async () => {
    const { fetch } = server({
      [POST]: (_url, init) => new Promise<Response>((_resolve, reject) => {
        init.signal?.addEventListener('abort', () => reject(init.signal?.reason))
      }),
    })
    await dashboard()
    await userEvent.click(button(CRITICAL) as HTMLElement)
    await act(async () => { await vi.advanceTimersByTimeAsync(29_000) })
    expect(assertive()).toBeEmptyDOMElement()
    expect(button(CRITICAL)).toBeDisabled()
    const before = requests(fetch, 'GET /alerts').length
    await act(async () => { await vi.advanceTimersByTimeAsync(1_500) })
    expect(await within(assertive()).findByText(OWN_WORDS.acknowledgeFailed)).toBeInTheDocument()
    // Only what is known: nothing is claimed of the record.
    expect(OWN_WORDS.acknowledgeFailed).toBe(
      'No usable answer arrived. Once the alerts are read again, they show whether it was recorded.')
    await waitFor(() => expect(button(CRITICAL)).toBeEnabled())
    expect(card(CRITICAL)).not.toHaveTextContent('Acknowledged')
    // The line may have been written although no answer came: the alerts say so.
    await waitFor(() => expect(requests(fetch, 'GET /alerts').length).toBeGreaterThan(before))
  })

  it('a read that never ends does not keep the buttons waiting for ever', async () => {
    let hang = false
    const { now } = server({
      [POST]: json(fixture('acknowledge_changed', 'recorded')),
      'GET /alerts': () => (hang ? new Promise<Response>(() => {}) : Response.json(now.alerts)),
    })
    await dashboard()
    hang = true
    await userEvent.click(button(CRITICAL) as HTMLElement)
    await act(async () => { await vi.advanceTimersByTimeAsync(29_000) })
    expect(button(CRITICAL)).toBeDisabled()
    await act(async () => { await vi.advanceTimersByTimeAsync(1_500) })
    await waitFor(() => expect(button(CRITICAL)).toBeEnabled())
  })

  it('the focus of a pressed button is kept: on its text once it is gone, on it after a refusal', async () => {
    let body: () => Response = () => Response.json(fixture('acknowledge_refusal', 'starting'), { status: 409 })
    const { record } = server({ [POST]: () => body() })
    await dashboard()
    const pressed = button(CRITICAL) as HTMLElement
    pressed.focus()
    await userEvent.keyboard('{Enter}')
    await within(assertive()).findByText(fixture('acknowledge_refusal', 'starting').detail)
    await waitFor(() => expect(button(CRITICAL)).toHaveFocus())
    body = () => {
      record()
      return Response.json(fixture('acknowledge_changed', 'recorded'))
    }
    // The page may have been scrolled while the answer was awaited: it stays where it is.
    const focus = vi.spyOn(HTMLElement.prototype, 'focus')
    await userEvent.keyboard('{Enter}')
    await waitFor(() => expect(within(card(CRITICAL)).getByText('Acknowledged 14:32 at 5,400 reads')).toHaveFocus())
    expect(focus.mock.calls).toEqual([[{ preventScroll: true }]])
  })

  it('the focus is not taken back from an operator who went elsewhere meanwhile', async () => {
    const answer = held(() => Response.json(fixture('acknowledge_changed', 'recorded')))
    const { now } = server({ [POST]: answer.handler })
    await dashboard()
    await userEvent.click(button(CRITICAL) as HTMLElement)
    // To another control, which then lost the focus again: nothing holds it when the answer comes.
    const other = within(card(HIGH)).getByRole('button', { name: 'Report' })
    act(() => {
      other.focus()
      other.blur()
    })
    expect(document.body).toHaveFocus()
    now.alerts = fixture('alerts', 'more_reads_since')
    await act(async () => answer.release())
    await within(card(CRITICAL)).findByText('Acknowledged 14:32 at 5,400 reads')
    await waitFor(() => expect(button(HIGH)).toBeEnabled())
    expect(document.body).toHaveFocus()
  })

  it('a log that could not be read is stated on the card, with no button', async () => {
    const { now } = server()
    now.alerts = fixture('alerts', 'acknowledgements_unreadable')
    await dashboard()
    expect(card(CRITICAL)).toHaveTextContent('The acknowledgements could not be read')
    expect(button(CRITICAL)).toBeNull()
  })

  it('the line stands under the banner, and the verdict\'s words are unchanged', async () => {
    const { now } = server()
    now.verdict = { ...fixture('verdict', 'action_required_acknowledged'), acknowledgements: null }
    await dashboard()
    const banner = () => screen.getByRole('region', { name: OWN_WORDS.banner })
    const strip = () => screen.getByRole('link', { name: /verdict/i })
    const announced = () => [...document.querySelectorAll('[aria-live]')].map((el) => el.textContent).join('|')
    const words = () => ({ banner: banner().textContent, bannerStyle: banner().getAttribute('style'),
      strip: strip().textContent, stripTitle: strip().getAttribute('title'), stripStyle: strip().getAttribute('style'),
      announced: announced() })
    const before = words()
    expect(document.querySelectorAll('.nm-ack-line')).toHaveLength(0)

    now.verdict = fixture('verdict', 'action_required_acknowledged')
    await emit('alerts.acknowledged')
    // Once: the strip above repeats the verdict here, not the line.
    const line = await screen.findByText(now.verdict.acknowledgements as string)
    expect(main()).toContainElement(line)
    expect(banner()).not.toContainElement(line)
    expect(banner().nextElementSibling).toContainElement(line)
    expect(words()).toEqual(before)
  })

  it('the strip carries the line on the other pages, below its link', async () => {
    const { now } = server()
    now.verdict = fixture('verdict', 'action_required_acknowledged')
    const { router } = await renderApp({ url: '/organisms?sample=barcode01' })
    const header = within(screen.getByRole('banner'))
    const line = await header.findByText(now.verdict.acknowledgements as string)
    const strip = header.getByRole('link', { name: /verdict/i })
    expect(strip).not.toContainElement(line)
    expect(strip.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(line.closest('[aria-live]')).toBeNull()
    // On the Dashboard the line stands under the banner.
    await act(async () => { await router.navigate({ to: '/' }) })
    await waitFor(() => expect(header.queryByText(now.verdict.acknowledgements as string)).toBeNull())
    expect(within(main()).getByText(now.verdict.acknowledgements as string)).toBeInTheDocument()
  })

  it('the report dialog offers it only for an action-required organism', async () => {
    const { now, record, fetch } = server({ [POST]: () => {
      record()
      return Response.json(fixture('acknowledge_changed', 'recorded'))
    } })
    const { router } = await dashboard('/?report=alert:100001&sample=barcode02')
    const dialog = await screen.findByRole('dialog')
    // One sample's reads are the report's; the alert's are stated beside the button, and are what is sent.
    const shown = now.report
    expect(shown.report.reads).toBe(60)
    const offered = await within(dialog).findByRole('button', { name: 'Acknowledge' })
    expect(within(dialog).getByText('The alert counts 966 reads in all samples.')).toBeInTheDocument()
    expect(await axeViolations(dialog)).toEqual([])
    await userEvent.click(offered)
    expect(requests(fetch, POST).map((r) => r.body)).toEqual([
      { results_dir: shown.results_dir, entry: shown.entry, reads: 966 }])
    expect(await within(dialog).findByText(/Acknowledged 14:32 at 966 reads/)).toBeInTheDocument()
    await waitFor(() => expect(within(dialog).queryByRole('button', { name: /^Acknowledge/ })).toBeNull())
    // The dialog is modal: its answer is announced in it, once, and nowhere else.
    expect(screen.getAllByText('Acknowledged Francisella tularensis at 5,400 reads.')).toHaveLength(1)
    expect(dialog).toContainElement(screen.getByText('Acknowledged Francisella tularensis at 5,400 reads.'))
    // Read and closed with the dialog.
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(screen.queryByText('Acknowledged Francisella tularensis at 5,400 reads.')).toBeNull()

    // A watched organism below ACTION REQUIRED: neither the sentence nor a button.
    now.report = fixture('pathogen_report', 'below_threshold_watched')
    await act(async () => { await router.navigate({ to: '/', search: { report: 'alert:100001', sample: undefined } as never }) })
    await emit('alerts.acknowledged')
    const second = await screen.findByRole('dialog')
    await within(second).findByText(now.report.report.name)
    expect(within(second).queryByRole('button', { name: /^Acknowledge/ })).toBeNull()
    expect(second).not.toHaveTextContent('The alert counts')
  })

  it('an answer that comes after the dialog was closed is announced on the page', async () => {
    const answer = held(() => Response.json(fixture('acknowledge_refusal', 'not_recorded'), { status: 409 }))
    server({ [POST]: answer.handler })
    await dashboard('/?report=alert:100001')
    const dialog = await screen.findByRole('dialog')
    await userEvent.click(await within(dialog).findByRole('button', { name: 'Acknowledge' }))
    await userEvent.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await act(async () => answer.release())
    expect(await within(assertive()).findByText(fixture('acknowledge_refusal', 'not_recorded').detail)).toBeInTheDocument()
  })

  it('alerts.acknowledged reads the alerts, the verdict and an open report again', async () => {
    const { fetch, record } = server()
    await dashboard('/?report=alert:100001')
    const dialog = await screen.findByRole('dialog')
    await within(dialog).findByRole('button', { name: 'Acknowledge' })
    const count = (key: string) => requests(fetch, key).length
    const watched = ['GET /alerts', 'GET /verdict', `GET ${ROUTE}`]
    const before = watched.map(count)
    const others = ['GET /samples', 'GET /dashboard', 'GET /dashboard/samples', 'GET /run/status'].map(count)
    record()
    await emit('alerts.acknowledged')
    await waitFor(() => expect(watched.map(count)).toEqual(before.map((n) => n + 1)))
    expect(await within(dialog).findByText(/Acknowledged 14:32 at 966 reads/)).toBeInTheDocument()
    expect(['GET /samples', 'GET /dashboard', 'GET /dashboard/samples', 'GET /run/status'].map(count)).toEqual(others)
  })
})
