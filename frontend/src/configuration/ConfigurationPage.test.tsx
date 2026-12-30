import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import cases from '@fixtures/rules.config_numbers.json'
import type {
  ConfigFieldView, ConfigFoldersResponse, ConfigurationResponse, ConfigurationViewModel,
} from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { OWN_WORDS as FOLDER_OWN_WORDS, WORDS as FOLDER_WORDS } from '../components/folderWords'
import { page } from '../run/context'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConfigurationPage } from './ConfigurationPage'
import { DRAFT_KEY } from './draft'
import { PATH_CHECK_PAUSE_MS } from './Field'
import { fieldsByKey, fieldState, isShown, numberRefusals } from './form'
import { OWN_WORDS, WORDS } from './words'

type Handler = (url: URL, init: RequestInit) => Response | Promise<Response>
type Routes = Record<string, Handler>

const answer = (name: string): ConfigurationResponse => structuredClone(fixture('configuration', name))
const viewOf = (name: string): ConfigurationViewModel => answer(name).view as ConfigurationViewModel
const json = (body: unknown, code = 200) => () => Response.json(body, { status: code })
const body = (view: ConfigurationViewModel, extra: Partial<ConfigurationResponse> = {}): ConfigurationResponse =>
  ({ epoch: 1, view, notice: null, refusal: null, stale: null, ...extra })

/** The view with each field of `key` changed by `change`. */
function withField(view: ConfigurationViewModel, key: string, change: Partial<ConfigFieldView>): ConfigurationViewModel {
  return {
    ...view,
    groups: view.groups.map((g) => ({ ...g, fields: g.fields.map((f) => (f.key === key ? { ...f, ...change } : f)) })),
  }
}

/** Replace fetch: `routes` by "METHOD /path" under /api/v1 (query string apart); any other request rejects. */
function serve(routes: Routes) {
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://127.0.0.1')
    const route = routes[`${init.method ?? 'GET'} ${url.pathname.replace(/^\/api\/v1/, '')}`]
    if (!route) throw new TypeError(`no answer for ${init.method ?? 'GET'} ${String(input)}`)
    return route(url, init)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

/** The requests made to "METHOD /path", with their URL and body. */
function requests(fn: ReturnType<typeof serve>, key: string): { url: URL; body: unknown }[] {
  return fn.mock.calls
    .map(([input, init]) => ({ url: new URL(String(input), 'http://127.0.0.1'), init: (init ?? {}) as RequestInit }))
    .filter(({ url, init }) => `${init.method ?? 'GET'} ${url.pathname.replace(/^\/api\/v1/, '')}` === key)
    .map(({ url, init }) => ({ url, body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined }))
}

async function show(view: ConfigurationViewModel, routes: Routes = {}) {
  const fn = serve({ 'GET /config': json(body(view)), ...routes })
  const result = await renderWithData(<ConfigurationPage />)
  await screen.findByRole('button', { name: WORDS.apply })
  return { ...result, fetch: fn }
}

/**
 * An answer whose body is read without the network stack: a Response's body
 * is read on Node's own (real) clock, which a fully controlled fake clock
 * would leave waiting.
 */
function now(data: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, json: async () => data } as unknown as Response
}

/** Show the page with a fully controlled fake clock: no waitFor, time moves only by tick(). */
async function showControlled(view: ConfigurationViewModel, routes: Routes = {}) {
  const fn = serve({ 'GET /config': () => now(body(view)), ...routes })
  const result = await renderWithData(<ConfigurationPage />)
  await settle()
  expect(screen.getByRole('button', { name: WORDS.apply })).toBeInTheDocument()
  return { ...result, fetch: fn }
}

/** Move the fake clock by exactly `ms` and let what is due run. */
async function tick(ms: number) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms) })
  for (let i = 0; i < 3; i++) await act(async () => { await vi.advanceTimersByTimeAsync(0) })
}

/** Let answers already requested reach the page: the clock moves by 2 ms in all. */
async function settle() {
  await tick(1)
  await tick(1)
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

/** Open every advanced group of the form. */
async function openAll(view: ConfigurationViewModel) {
  for (const g of view.groups.filter((g) => g.advanced)) {
    const toggle = screen.getByRole('button', { name: g.title })
    if (toggle.getAttribute('aria-expanded') !== 'true') fireEvent.click(toggle)
  }
}

const input = (label: string) => screen.getByLabelText(label) as HTMLInputElement
const applyButton = () => screen.getByRole('button', { name: WORDS.apply })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.notices })
const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })

/** Every field's words replaced by sentinels, with sentinel bounds on the number fields. */
function sentinelView(): ConfigurationViewModel {
  const view = viewOf('default')
  return {
    ...view,
    groups: view.groups.map((g) => ({
      ...g,
      title: `SENTINEL group ${g.title}`,
      note: `SENTINEL note ${g.title}`,
      tooltip: g.advanced ? null : `SENTINEL group tip ${g.title}`,
      fields: g.fields.map((f) => ({
        ...f,
        label: `SENTINEL label ${f.key}`,
        help: `SENTINEL help ${f.key}`,
        tooltip: `SENTINEL tip ${f.key}`,
        badge: `SENTINEL badge ${f.key}`,
        placeholder: f.kind === 'switch' || f.options.length > 0 ? f.placeholder : `SENTINEL placeholder ${f.key}`,
        by_mode: f.by_mode.map((m) => ({ ...m, help: `SENTINEL help ${f.key} ${m.mode}` })),
        options: f.options.map((o) => ({ ...o, label: `SENTINEL option ${o.value}` })),
        ...(f.kind === 'integer' ? { minimum: 3, maximum: 7, refusal: `SENTINEL refusal ${f.key}` } : {}),
      })),
    })),
  }
}

// Each test renders the whole form and queries it through jsdom's
// accessibility tree, which is slow: "every field renders Python's label,
// help and bounds" takes 1.5 s on a laptop and passed vitest's 5 s default on
// a CI runner (PR #104, 2026-12-14).
describe('ConfigurationPage', { timeout: 30_000 }, () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
    window.sessionStorage.clear()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
    window.sessionStorage.clear()
  })

  it("every field renders Python's label, help and bounds", async () => {
    const view = sentinelView()
    const { fetch } = await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    await openAll(view)
    const fields = fieldsByKey(view)
    for (const g of view.groups) {
      expect(screen.getByText(g.note as string)).toBeInTheDocument()
      if (g.tooltip) expect(screen.getByRole('heading', { name: g.title })).toHaveAccessibleDescription(g.tooltip)
      for (const f of g.fields) {
        if (!isShown(f, fields, null)) {
          expect(screen.queryByLabelText(f.label), f.key).toBeNull()
          continue
        }
        const control = screen.getByLabelText(f.label)
        const help = fieldState(f, 'batch').help as string
        expect(control, f.key).toHaveAccessibleDescription(expect.stringContaining(help))
        expect(control, f.key).toHaveAccessibleDescription(expect.stringContaining(f.tooltip as string))
        expect(screen.getByText(f.badge as string), f.key).toBeInTheDocument()
        if (f.kind === 'choice' || (f.kind === 'source' && f.options.length > 0)) {
          for (const o of f.options) expect(within(control).getByRole('option', { name: o.label }), f.key).toBeInTheDocument()
        } else if (f.kind !== 'switch' && f.kind !== 'multi') {
          expect(control.getAttribute('placeholder'), f.key).toBe(f.placeholder)
        }
      }
    }
    // The bounds are Python's: 7 is within the sentinel bounds, 8 is not.
    const label = 'SENTINEL label update_interval_seconds'
    fireEvent.change(input(label), { target: { value: '8' } })
    fireEvent.click(applyButton())
    expect(await screen.findAllByText('SENTINEL refusal update_interval_seconds')).not.toHaveLength(0)
    expect(input(label)).toHaveAccessibleDescription(expect.stringContaining('SENTINEL refusal update_interval_seconds'))
    expect(requests(fetch, 'PUT /config')).toHaveLength(0)
  })

  it('one click changes one negative control and keeps the others', async () => {
    const view = viewOf('default')
    const field = fieldsByKey(view).get('negative_control_samples') as ConfigFieldView
    field.options = ['barcode01', 'barcode02', 'barcode03'].map((v) => ({ value: v, label: v }))
    field.value_text = ['barcode01', 'barcode03']
    const { fetch } = await show(view, { 'PUT /config': json(body(view, { notice: { title: 't', message: 'm', level: 'success' } })) })
    const group = screen.getByRole('group', { name: field.label })
    expect(within(group).getByText(OWN_WORDS.chosen(['barcode01', 'barcode03']))).toBeInTheDocument()
    fireEvent.click(within(group).getByRole('checkbox', { name: 'barcode02' }))
    expect(within(group).getByText(OWN_WORDS.chosen(['barcode01', 'barcode02', 'barcode03']))).toBeInTheDocument()
    fireEvent.click(within(group).getByRole('checkbox', { name: 'barcode01' }))
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
    expect(requests(fetch, 'PUT /config')[0].body).toEqual({
      version: view.version, values: { negative_control_samples: ['barcode02', 'barcode03'] } })
  })

  it('numbers are checked with the shared grammar before Apply', async () => {
    // Every case of the case file, through the check Apply makes.
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      const field = {
        ...viewOf('default').groups[0].fields[0],
        key: c.key, kind: c.kind as ConfigFieldView['kind'], minimum: c.minimum, maximum: c.maximum,
        minimum_exclusive: c.minimum_exclusive, refusal: `SENTINEL ${c.key}`, by_mode: [],
      }
      const single = { ...viewOf('default'), groups: [{ title: 't', advanced: false, note: null, tooltip: null, fields: [field] }] }
      const refused = numberRefusals(single, { [c.key]: c.text })
      expect(refused, `${c.key} ${JSON.stringify(c.text)}`).toEqual(c.accepted ? {} : { [c.key]: `SENTINEL ${c.key}` })
    }

    // On the page: a refused text sends nothing and names the field; an accepted one is sent as typed.
    const view = viewOf('default')
    const { fetch } = await show(view, { 'PUT /config': json(body(view, { notice: { title: 't', message: 'm', level: 'success' } })) })
    await openAll(view)
    const field = fieldsByKey(view).get('update_interval_seconds') as ConfigFieldView
    fireEvent.change(input(field.label), { target: { value: '１０' } })
    fireEvent.click(applyButton())
    const alert = await waitFor(() => assertive())
    expect(alert).toHaveTextContent(WORDS.invalidTitle)
    expect(alert).toHaveTextContent(WORDS.invalidMessage)
    expect(input(field.label)).toHaveAccessibleDescription(expect.stringContaining(field.refusal as string))
    expect(requests(fetch, 'PUT /config')).toHaveLength(0)

    fireEvent.change(input(field.label), { target: { value: ' 30 ' } })
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
    expect(requests(fetch, 'PUT /config')[0].body).toEqual({ version: view.version, values: { update_interval_seconds: ' 30 ' } })
  })

  it("a refused Apply shows each field's sentence beside it", async () => {
    const view = viewOf('default')
    const refusal = {
      title: 'SENTINEL title', message: 'SENTINEL message', level: 'danger' as const,
      fields: { analysis_name: 'SENTINEL analysis', kraken2_confidence: 'SENTINEL confidence' },
    }
    await show(view, { 'PUT /config': json({ epoch: 1, view: null, notice: null, stale: null, refusal }, 409) })
    const fields = fieldsByKey(view)
    const name = fields.get('analysis_name') as ConfigFieldView
    fireEvent.change(input(name.label), { target: { value: 'SENTINEL typed' } })
    fireEvent.click(applyButton())
    const alert = await waitFor(() => assertive())
    await within(alert).findByText('SENTINEL title')
    expect(alert).toHaveTextContent('SENTINEL message')
    expect(input(name.label)).toHaveAccessibleDescription(expect.stringContaining('SENTINEL analysis'))
    // A field in a closed group: its group is opened to show the sentence.
    const confidence = fields.get('kraken2_confidence') as ConfigFieldView
    expect(input(confidence.label)).toHaveAccessibleDescription(expect.stringContaining('SENTINEL confidence'))
    // Nothing was applied: the edit is kept.
    expect(input(name.label).value).toBe('SENTINEL typed')
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()
  })

  it('Apply sends the version the page edited', async () => {
    const v1 = viewOf('default')
    const v2 = { ...withField(v1, 'update_interval_seconds', { value_text: '45' }), version: 'SENTINEL-v2', edit_version: 'SENTINEL-v2' }
    let current = v1
    const { fetch } = await show(v1, {
      'GET /config': () => Response.json(body(current)),
      'PUT /config': json(body(v2, { notice: { title: 't', message: 'm', level: 'success' } })),
    })
    // No edit: Apply sends the version shown and no value.
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
    expect(requests(fetch, 'PUT /config')[0].body).toEqual({ version: v1.version, values: {} })
    await waitFor(() => expect(applyButton()).toBeEnabled())

    // An edit made on v2, then a change elsewhere (v3): Apply sends v2, the version edited.
    current = v2
    await emit('config.changed')
    const name = fieldsByKey(v2).get('analysis_name') as ConfigFieldView
    fireEvent.change(input(name.label), { target: { value: 'run 7' } })
    current = { ...v2, version: 'SENTINEL-v3', edit_version: 'SENTINEL-v3' }
    await emit('config.changed')
    await screen.findByText(WORDS.staleDraft)
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(2))
    expect(requests(fetch, 'PUT /config')[1].body).toEqual({ version: 'SENTINEL-v2', values: { analysis_name: 'run 7' } })
  })

  it('a stale answer shows the current values and the stale sentence', async () => {
    const view = viewOf('default')
    const name = fieldsByKey(view).get('analysis_name') as ConfigFieldView
    const current = { ...withField(view, 'analysis_name', { value_text: 'SENTINEL current' }), version: 'SENTINEL-v9' }
    await show(view, {
      'PUT /config': json({ epoch: 2, view: null, notice: null, refusal: null, stale: { view: current, message: 'SENTINEL stale' } }, 409),
    })
    fireEvent.change(input(name.label), { target: { value: 'mine' } })
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()
    fireEvent.click(applyButton())
    const alert = await waitFor(() => assertive())
    await within(alert).findByText('SENTINEL stale')
    await waitFor(() => expect(input(name.label).value).toBe('SENTINEL current'))
    // The edit was based on an older configuration: it is dropped, not kept beside the current values.
    expect(screen.queryByText(WORDS.modified)).toBeNull()
    expect(screen.queryByText(WORDS.staleDraft)).toBeNull()
    expect(window.sessionStorage.getItem(DRAFT_KEY)).toBeNull()
  })

  it('config.changed with a newer version marks the draft as based on an older configuration', async () => {
    const v1 = viewOf('default')
    let current = v1
    await show(v1, { 'GET /config': () => Response.json(body(current)) })
    // Without a draft, a newer version only shows the new values.
    current = { ...withField(v1, 'update_interval_seconds', { value_text: '45' }), version: 'SENTINEL-v2', edit_version: 'SENTINEL-v2' }
    await emit('config.changed')
    await openAll(v1)
    const interval = fieldsByKey(v1).get('update_interval_seconds') as ConfigFieldView
    await waitFor(() => expect(input(interval.label).value).toBe('45'))
    expect(screen.queryByText(WORDS.staleDraft)).toBeNull()

    const name = fieldsByKey(v1).get('analysis_name') as ConfigFieldView
    fireEvent.change(input(name.label), { target: { value: 'mine' } })
    current = { ...withField(current, 'update_interval_seconds', { value_text: '50' }), version: 'SENTINEL-v3', edit_version: 'SENTINEL-v3' }
    await emit('config.changed')
    expect(await screen.findByText(WORDS.staleDraft)).toBeInTheDocument()
    // The draft is kept; the fields it did not edit show the current values.
    expect(input(name.label).value).toBe('mine')
    expect(input(interval.label).value).toBe('50')
  })

  it("mode-aware fields follow Python's enabled state", async () => {
    const view = viewOf('default')
    const fields = fieldsByKey(view)
    const { fetch } = await show(view, { 'PUT /config': json(body(view, { notice: { title: 't', message: 'm', level: 'success' } })) })
    await openAll(view)
    const incremental = fields.get('kraken2_enable_incremental') as ConfigFieldView
    const chunking = fields.get('batch_chunking') as ConfigFieldView
    const mode = fields.get('processing_mode') as ConfigFieldView
    const realtime = (f: ConfigFieldView) => f.by_mode.find((m) => m.mode === 'realtime') as ConfigFieldView['by_mode'][number]
    expect(input(incremental.label)).toBeEnabled()
    // Turned off in batch mode, then real time chosen: Python holds it on and disabled.
    fireEvent.click(input(incremental.label))
    expect(input(incremental.label).checked).toBe(false)
    fireEvent.change(input(mode.label), { target: { value: 'realtime' } })
    expect(input(incremental.label)).toBeDisabled()
    expect(input(incremental.label).checked).toBe(realtime(incremental).value)
    expect(input(incremental.label)).toHaveAccessibleDescription(expect.stringContaining(realtime(incremental).help as string))
    expect(input(chunking.label)).toBeDisabled()
    expect(input(chunking.label)).toHaveAccessibleDescription(expect.stringContaining(realtime(chunking).help as string))
    // Apply sends the mode, not the value of a field the mode holds disabled.
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
    expect(requests(fetch, 'PUT /config')[0].body).toEqual({ version: view.version, values: { processing_mode: 'realtime' } })
  })

  it("a path field shows Python's feedback after a pause in typing", async () => {
    // A fully controlled clock: time moves only when the test moves it.
    vi.useFakeTimers({ shouldAdvanceTime: false, toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] })
    const view = viewOf('default')
    const field = fieldsByKey(view).get('nanopore_output_directory') as ConfigFieldView
    const { fetch } = await showControlled(view, {
      'GET /config/path-check': (url) => now({
        field: url.searchParams.get('field'),
        feedback: { level: 'warning', sentence: `SENTINEL feedback ${url.searchParams.get('text')}` },
      }),
    })
    const checked = () => requests(fetch, 'GET /config/path-check').map((r) => r.url.searchParams.get('text'))
    // The value the page opened with is checked at once: nothing is being typed.
    expect(checked()).toContain(field.value_text)
    await settle()
    expect(screen.getByText(`SENTINEL feedback ${field.value_text as string}`)).toBeInTheDocument()

    fireEvent.change(input(field.label), { target: { value: '/typed/a' } })
    await tick(PATH_CHECK_PAUSE_MS - 1)
    fireEvent.change(input(field.label), { target: { value: '/typed/ab' } })
    // Typing went on before the pause: nothing about either text yet.
    await tick(PATH_CHECK_PAUSE_MS - 1)
    expect(checked()).not.toContain('/typed/a')
    expect(checked()).not.toContain('/typed/ab')
    expect(screen.queryByText(/SENTINEL feedback \/(typed|data\/reads)/)).toBeNull()
    // One millisecond later the pause is complete: the text is checked.
    await tick(1)
    expect(checked()).toContain('/typed/ab')
    expect(checked()).not.toContain('/typed/a')
    await settle()
    expect(requests(fetch, 'GET /config/path-check').at(-1)?.url.searchParams.get('field')).toBe(field.key)
    expect(screen.getByText('SENTINEL feedback /typed/ab')).toBeInTheDocument()
    expect(input(field.label)).toHaveAccessibleDescription(expect.stringContaining('SENTINEL feedback /typed/ab'))
  })

  it('a path typed again is checked again, and a reopened folder dialog lists again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: false, toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] })
    const view = viewOf('default')
    const field = fieldsByKey(view).get('kraken_db') as ConfigFieldView
    let answer = 'SENTINEL missing'
    let listing = 'SENTINEL old'
    const { fetch } = await showControlled(view, {
      'GET /config/path-check': (url) => now({
        field: url.searchParams.get('field'), feedback: { level: 'danger', sentence: `${answer} ${url.searchParams.get('text')}` },
      }),
      'GET /config/folders': () => now({
        path: '/r', parent: '/', more: null, error: null, folders: [{ name: listing, path: `/r/${listing}`, link: false }],
      }),
    })
    const checked = (text: string) => requests(fetch, 'GET /config/path-check')
      .filter((r) => r.url.searchParams.get('text') === text).length
    fireEvent.change(input(field.label), { target: { value: '/mnt/db' } })
    await tick(PATH_CHECK_PAUSE_MS)
    await settle()
    expect(screen.getByText('SENTINEL missing /mnt/db')).toBeInTheDocument()
    // The drive is mounted; the same text typed again is asked about again.
    answer = 'SENTINEL found'
    fireEvent.change(input(field.label), { target: { value: '/mnt/d' } })
    await tick(PATH_CHECK_PAUSE_MS)
    await settle()
    fireEvent.change(input(field.label), { target: { value: '/mnt/db' } })
    await tick(PATH_CHECK_PAUSE_MS)
    await settle()
    expect(checked('/mnt/db')).toBe(2)
    expect(screen.getByText('SENTINEL found /mnt/db')).toBeInTheDocument()
    expect(screen.queryByText('SENTINEL missing /mnt/db')).toBeNull()

    const browse = () => screen.getByRole('button', { name: `${WORDS.browse} ${field.label}` })
    fireEvent.click(browse())
    await settle()
    expect(screen.getByRole('button', { name: 'SENTINEL old' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: FOLDER_WORDS.folderCancel }))
    await tick(1000)
    listing = 'SENTINEL new'
    fireEvent.click(browse())
    await settle()
    expect(screen.getByRole('button', { name: 'SENTINEL new' })).toBeInTheDocument()
    expect(requests(fetch, 'GET /config/folders')).toHaveLength(2)
  })

  it('a field a mode holds shows the stored value again when the draft leaves that mode', async () => {
    const view = viewOf('held_values_realtime')
    const fields = fieldsByKey(view)
    const incremental = fields.get('kraken2_enable_incremental') as ConfigFieldView
    const mode = fields.get('processing_mode') as ConfigFieldView
    expect(mode.value_text).toBe('realtime')
    const { fetch } = await show(view, {
      'GET /config/path-check': json({ field: 'x', feedback: null }),
      'PUT /config': json(body(view, { notice: { title: 't', message: 'm', level: 'success' } })),
    })
    await openAll(view)
    // Real time holds it on and disabled.
    expect(input(incremental.label)).toBeDisabled()
    expect(input(incremental.label).checked).toBe(true)
    // In batch mode it is the configuration's own value, off, and Apply keeps that.
    fireEvent.change(input(mode.label), { target: { value: 'batch' } })
    expect(input(incremental.label)).toBeEnabled()
    expect(input(incremental.label).checked).toBe(false)
    fireEvent.click(applyButton())
    await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
    expect(requests(fetch, 'PUT /config')[0].body).toEqual({ version: view.version, values: { processing_mode: 'batch' } })
  })

  it('the auto-detect note is not shown while the input folder or the sample handling is edited', async () => {
    const view = viewOf('default')
    const fields = fieldsByKey(view)
    const handling = fields.get('sample_handling') as ConfigFieldView
    const folder = fields.get('nanopore_output_directory') as ConfigFieldView
    expect(handling.note).not.toBeNull()
    expect(handling.note_follows).toEqual(['nanopore_output_directory', 'sample_handling'])
    await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    expect(screen.getByText(handling.note as string)).toBeInTheDocument()
    fireEvent.change(input(folder.label), { target: { value: '/elsewhere' } })
    expect(screen.queryByText(handling.note as string)).toBeNull()
    fireEvent.change(input(folder.label), { target: { value: folder.value_text as string } })
    expect(screen.getByText(handling.note as string)).toBeInTheDocument()
    fireEvent.change(input(handling.label), { target: { value: 'per_file' } })
    expect(screen.queryByText(handling.note as string)).toBeNull()
  })

  it("the folder dialog lists Python's directories and writes the chosen path into the field", async () => {
    const view = viewOf('default')
    const field = fieldsByKey(view).get('kraken_db') as ConfigFieldView
    const root: ConfigFoldersResponse = {
      path: '/SENTINEL root', parent: '/', more: 'SENTINEL more', error: null, files: [],
      folders: [
        { name: 'SENTINEL a', path: '/SENTINEL root/SENTINEL a', link: false },
        { name: 'SENTINEL b', path: '/SENTINEL root/SENTINEL b', link: true },
      ],
    }
    const inner: ConfigFoldersResponse = { path: '/SENTINEL root/SENTINEL a', parent: '/SENTINEL root', folders: [], more: null, error: null, files: [] }
    const { fetch } = await show(view, {
      'GET /config/path-check': json({ field: 'kraken_db', feedback: null }),
      'GET /config/folders': (url) => {
        const path = url.searchParams.get('path')
        if (path === null) return Response.json(root)
        if (path === '~') return Response.json({ path: '/home', parent: '/', folders: [], more: null, error: 'SENTINEL error' })
        // The server lists the folder by its normalised path (here without the trailing slash).
        return Response.json(path.replace(/\/$/, '') === inner.path ? inner : root)
      },
    })
    fireEvent.click(screen.getByRole('button', { name: `${WORDS.browse} ${field.label}` }))
    const dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    // The listing starts at the field's value (the server is told which field).
    await within(dialog).findByRole('button', { name: 'SENTINEL a' })
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('field')).toBe(field.key)
    expect(within(dialog).getByRole('button', { name: /SENTINEL b/ })).toHaveAccessibleName(`SENTINEL b ${FOLDER_OWN_WORDS.folderLink}`)
    expect(within(dialog).getByText('SENTINEL more')).toBeInTheDocument()
    expect(within(dialog).getByLabelText(FOLDER_OWN_WORDS.folderPath)).toHaveValue('/SENTINEL root')

    fireEvent.click(within(dialog).getByRole('button', { name: 'SENTINEL a' }))
    expect(await within(dialog).findByText(FOLDER_WORDS.folderEmpty)).toBeInTheDocument()
    expect(within(dialog).getByLabelText(FOLDER_OWN_WORDS.folderPath)).toHaveValue('/SENTINEL root/SENTINEL a')

    // Home: a folder the server cannot list states its sentence, and nothing can be selected there.
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderHome }))
    expect(await within(dialog).findByText('SENTINEL error')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect })).toBeDisabled()
    // Back to the folder chosen (typed, then Enter), and Select writes the folder
    // the server listed into the field, not the text typed.
    const box = within(dialog).getByLabelText(FOLDER_OWN_WORDS.folderPath)
    fireEvent.change(box, { target: { value: `${inner.path}/` } })
    fireEvent.keyDown(box, { key: 'Enter' })
    await within(dialog).findByText(FOLDER_WORDS.folderEmpty)
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: FOLDER_WORDS.folderTitle })).toBeNull())
    expect(input(field.label).value).toBe(inner.path)
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()
  })

  it('the run-pinned note is shown during a run', async () => {
    const pinned = viewOf('run_pinned')
    expect(pinned.run_pinned).toBe(true)
    const { unmount } = await show(pinned, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    expect(screen.getByText(pinned.pinned_note as string)).toBeInTheDocument()
    const folder = fieldsByKey(pinned).get('nanopore_output_directory') as ConfigFieldView
    expect(input(folder.label)).toHaveAccessibleDescription(expect.stringContaining(folder.note as string))
    expect(screen.getByText(pinned.derived_results_folder)).toBeInTheDocument()
    unmount()

    const idle = viewOf('default')
    await show(idle, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    expect(screen.queryByText(pinned.pinned_note as string)).toBeNull()
  })

  it('a button that sent a request is disabled until the answer', async () => {
    const view = viewOf('default')
    let release: (r: Response) => void = () => {}
    const outcomes: (() => Promise<Response>)[] = [
      () => new Promise((resolve) => { release = resolve }),
      () => Promise.reject(new TypeError('network down')),
      async () => Response.json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, { status: 403 }),
    ]
    await show(view, { 'PUT /config': () => (outcomes.shift() as () => Promise<Response>)() })
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})

    fireEvent.click(applyButton())
    await waitFor(() => expect(applyButton()).toBeDisabled())
    await act(async () => {
      release(Response.json(body(view, { notice: { title: 'SENTINEL applied', message: 'SENTINEL now', level: 'success' } })))
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => expect(applyButton()).toBeEnabled())
    expect(within(polite()).getByText('SENTINEL applied')).toBeInTheDocument()
    expect(polite()).toHaveTextContent('SENTINEL now')

    // A request that got no answer: the page's own words, and Apply again.
    fireEvent.click(applyButton())
    await waitFor(() => expect(within(assertive()).getByText(OWN_WORDS.requestFailed)).toBeInTheDocument())
    expect(applyButton()).toBeEnabled()

    // A 403: the server's sentence, and Reload where it can help.
    fireEvent.click(applyButton())
    await waitFor(() => expect(within(assertive()).getByText('SENTINEL restart')).toBeInTheDocument())
    expect(applyButton()).toBeEnabled()
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(within(assertive()).getByRole('button', { name: 'Reload' }))
    expect(reload).toHaveBeenCalledTimes(1)
  })

  it("the page opens with Dash's heading, introduction and footnote, and names its configuration", async () => {
    const view = { ...viewOf('default'), source_name: 'SENTINEL source', derived_results_folder: '/SENTINEL/results/run' }
    await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    expect(screen.getByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    expect(screen.getByText(WORDS.intro)).toBeInTheDocument()
    expect(screen.getByText(WORDS.footnote)).toBeInTheDocument()
    expect(screen.getByText('SENTINEL source')).toBeInTheDocument()
    expect(screen.getByText('/SENTINEL/results/run')).toBeInTheDocument()
    expect(applyButton()).toHaveAccessibleDescription(WORDS.applyTitle)
    expect(screen.queryByText(WORDS.modified)).toBeNull()
  })

  it('the advanced groups start collapsed and render no field until opened', async () => {
    const view = viewOf('default')
    await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    for (const g of view.groups) {
      const shown = g.fields.find((f) => f.shown) as ConfigFieldView
      if (!g.advanced) {
        expect(screen.getByLabelText(shown.label), g.title).toBeInTheDocument()
        continue
      }
      const toggle = screen.getByRole('button', { name: g.title })
      expect(toggle).toHaveAttribute('aria-expanded', 'false')
      expect(screen.queryByLabelText(shown.label), g.title).toBeNull()
      fireEvent.click(toggle)
      expect(toggle).toHaveAttribute('aria-expanded', 'true')
      expect(screen.getByLabelText(shown.label), g.title).toBeInTheDocument()
      if (g.note) expect(screen.getByText(g.note)).toBeInTheDocument()
    }
    fireEvent.click(screen.getByRole('button', { name: WORDS.databaseTitle }))
    expect(screen.getByText(WORDS.databaseNote)).toBeInTheDocument()
  })

  it("a field Python shows for some values of another follows the form's value", async () => {
    const view = viewOf('default')
    const fields = fieldsByKey(view)
    await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    await openAll(view)
    const name = fields.get('sample_name') as ConfigFieldView
    const handling = fields.get('sample_handling') as ConfigFieldView
    expect(screen.queryByLabelText(name.label)).toBeNull()
    fireEvent.change(input(handling.label), { target: { value: 'single_sample' } })
    expect(screen.getByLabelText(name.label)).toBeInTheDocument()
    const location = fields.get('pipeline_local_path') as ConfigFieldView
    const kind = fields.get('pipeline_source_type') as ConfigFieldView
    const branch = fields.get('pipeline_branch') as ConfigFieldView
    expect(screen.queryByLabelText(location.label)).toBeNull()
    expect(screen.getByLabelText(branch.label)).toBeInTheDocument()
    fireEvent.change(input(kind.label), { target: { value: 'local' } })
    expect(screen.getByLabelText(location.label)).toBeInTheDocument()
    expect(screen.queryByLabelText(branch.label)).toBeNull()
  })

  it('unsaved edits are kept when the page is opened again, and only Apply sends them', async () => {
    const view = viewOf('default')
    const name = fieldsByKey(view).get('analysis_name') as ConfigFieldView
    const first = await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    fireEvent.change(input(name.label), { target: { value: 'kept' } })
    first.unmount()
    const { fetch } = await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    expect(input(name.label).value).toBe('kept')
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()
    expect(requests(fetch, 'PUT /config')).toHaveLength(0)
    // Set back to the applied value, the field is no longer an edit.
    fireEvent.change(input(name.label), { target: { value: name.value_text as string } })
    expect(screen.queryByText(WORDS.modified)).toBeNull()
    expect(window.sessionStorage.getItem(DRAFT_KEY)).toBeNull()
  })

  it('a failed refetch keeps the form, its open groups and its notice, and marks it not current', async () => {
    const view = viewOf('default')
    let failing = false
    const refusal = { title: 'SENTINEL title', message: 'SENTINEL message', level: 'danger' as const, fields: { kraken2_confidence: 'SENTINEL confidence' } }
    await show(view, {
      'GET /config': () => (failing ? Response.json({ detail: 'down' }, { status: 503 }) : Response.json(body(view))),
      'GET /config/path-check': json({ field: 'x', feedback: null }),
      'PUT /config': json({ epoch: 1, view: null, notice: null, stale: null, refusal }, 409),
    })
    const confidence = fieldsByKey(view).get('kraken2_confidence') as ConfigFieldView
    const name = fieldsByKey(view).get('analysis_name') as ConfigFieldView
    fireEvent.change(input(name.label), { target: { value: 'mine' } })
    fireEvent.click(applyButton())
    await within(await waitFor(() => assertive())).findByText('SENTINEL title')
    const field = input(confidence.label)
    failing = true
    await emit('config.changed')
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    await waitFor(() => expect(document.querySelector('[data-stale-mark]')).not.toBeNull())
    // The same form: the same control, its sentence, the notice and the edit.
    expect(input(confidence.label)).toBe(field)
    expect(field).toHaveAccessibleDescription(expect.stringContaining('SENTINEL confidence'))
    expect(within(assertive()).getByText('SENTINEL title')).toBeInTheDocument()
    expect(input(name.label).value).toBe('mine')
  })

  it('the fields wait while Apply is answered, so no edit is lost', async () => {
    const view = viewOf('default')
    let release: (r: Response) => void = () => {}
    await show(view, {
      'GET /config/path-check': json({ field: 'x', feedback: null }),
      'PUT /config': () => new Promise((resolve) => { release = resolve }),
    })
    const name = fieldsByKey(view).get('analysis_name') as ConfigFieldView
    fireEvent.change(input(name.label), { target: { value: 'first' } })
    fireEvent.click(applyButton())
    await waitFor(() => expect(applyButton()).toBeDisabled())
    expect(input(name.label)).toBeDisabled()
    await act(async () => {
      release(Response.json(body({ ...withField(view, 'analysis_name', { value_text: 'first' }), version: 'SENTINEL-v2', edit_version: 'SENTINEL-v2' })))
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => expect(input(name.label)).toBeEnabled())
    expect(input(name.label).value).toBe('first')
  })

  it("a configuration the server will not show states the server's sentence, without a Retry that cannot help", async () => {
    serve({ 'GET /config': json({ detail: 'SENTINEL read refused', code: 'loopback', reload: false }, 403) })
    await renderWithData(<ConfigurationPage />)
    expect(await screen.findByText('SENTINEL read refused')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /retry/i })).toBeNull()
    expect(screen.queryByText(OWN_WORDS.configError)).toBeNull()
  })

  it('the page has no accessibility violations, with every group open', async () => {
    const view = viewOf('run_pinned')
    const { container } = await show(view, { 'GET /config/path-check': json({ field: 'x', feedback: null }) })
    await openAll(view)
    expect(await axeViolations(container)).toEqual([])
  })

  describe('final fix wave', () => {
    it("the offline switch alone does not mark the draft stale, and Apply sends the draft's edit version (F-I1)", async () => {
      const v1 = viewOf('default')
      let current = v1
      const { fetch } = await show(v1, {
        'GET /config': () => Response.json(body(current)),
        'PUT /config': json(body({ ...v1, version: 'SENTINEL-v3', edit_version: 'SENTINEL-v3' })),
      })
      const name = fieldsByKey(v1).get('analysis_name') as ConfigFieldView
      fireEvent.change(input(name.label), { target: { value: 'typed' } })
      // The header's switch moved the version, not the edit version.
      current = { ...v1, version: 'SENTINEL-v2', offline: !v1.offline, edit_version: v1.edit_version }
      await emit('config.changed')
      await waitFor(() => expect(requests(fetch, 'GET /config').length).toBeGreaterThan(1))
      await act(async () => { await vi.advanceTimersByTimeAsync(50) })
      expect(screen.queryByText(WORDS.staleDraft)).toBeNull()
      expect(input(name.label).value).toBe('typed')
      fireEvent.click(applyButton())
      await waitFor(() => expect(requests(fetch, 'PUT /config')).toHaveLength(1))
      expect(requests(fetch, 'PUT /config')[0].body).toEqual({ version: v1.edit_version, values: { analysis_name: 'typed' } })
      // A change made elsewhere moves the edit version: the draft is stale again.
      fireEvent.change(input(name.label), { target: { value: 'typed again' } })
      current = { ...v1, version: 'SENTINEL-v4', edit_version: 'SENTINEL-v4' }
      await emit('config.changed')
      expect(await screen.findByText(WORDS.staleDraft)).toBeInTheDocument()
    })

    it('a refetch that started before Apply cannot put the pre-Apply view back (F-m3)', async () => {
      const v1 = viewOf('default')
      const name = fieldsByKey(v1).get('analysis_name') as ConfigFieldView
      const applied = { ...withField(v1, 'analysis_name', { value_text: 'SENTINEL applied' }), version: 'SENTINEL-v2', edit_version: 'SENTINEL-v2' }
      let slow: ((r: Response) => void) | null = null
      let first = true
      await show(v1, {
        'GET /config': () => {
          if (first) { first = false; return Response.json(body(v1)) }
          return new Promise<Response>((resolve) => { slow = resolve })
        },
        'PUT /config': json(body(applied, { notice: { title: 't', message: 'm', level: 'success' } })),
      })
      await emit('config.changed')
      await waitFor(() => expect(slow).not.toBeNull())
      fireEvent.change(input(name.label), { target: { value: 'SENTINEL applied' } })
      fireEvent.click(applyButton())
      await waitFor(() => expect(input(name.label).value).toBe('SENTINEL applied'))
      await waitFor(() => expect(applyButton()).toBeEnabled())
      await act(async () => {
        ;(slow as unknown as (r: Response) => void)(Response.json(body(v1)))
        await vi.advanceTimersByTimeAsync(10)
      })
      expect(input(name.label).value).toBe('SENTINEL applied')
    })

    it('each dialog returns the focus to the button that opened it (F-m2)', async () => {
      const view = viewOf('default')
      const field = fieldsByKey(view).get('kraken_db') as ConfigFieldView
      await show(view, {
        'GET /config/presets': json({ presets: [], error: null }),
        'GET /config/path-check': json({ field: 'kraken_db', feedback: null }),
        'GET /config/folders': json({ path: '/SENTINEL', parent: '/', folders: [], more: null, error: null }),
      })
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      const cases: [string, string, string][] = [
        [WORDS.load, WORDS.loadTitle, WORDS.loadClose],
        [WORDS.save, WORDS.saveTitle, WORDS.saveCancel],
        [`${WORDS.browse} ${field.label}`, FOLDER_WORDS.folderTitle, FOLDER_WORDS.folderCancel],
      ]
      for (const [opener, title, close] of cases) {
        const trigger = screen.getByRole('button', { name: opener })
        await user.click(trigger)
        const dialog = await screen.findByRole('dialog', { name: title })
        await user.click(within(dialog).getByRole('button', { name: close }))
        await waitFor(() => expect(screen.queryByRole('dialog', { name: title })).toBeNull())
        await waitFor(() => expect(document.activeElement).toBe(trigger))
      }
    })
  })
})
