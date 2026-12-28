import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigPresetsResponse, ConfigurationResponse, ConfigurationViewModel } from '../api/client'
import { page } from '../run/context'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { held, json, requests, serve, type Routes } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConfigurationPage } from './ConfigurationPage'
import { OWN_WORDS, WORDS } from './words'

const viewOf = (name: string): ConfigurationViewModel =>
  structuredClone(fixture('configuration', name)).view as ConfigurationViewModel
const body = (view: ConfigurationViewModel, extra: Partial<ConfigurationResponse> = {}): ConfigurationResponse =>
  ({ epoch: 1, view, notice: null, refusal: null, stale: null, ...extra })
const presets = (): ConfigPresetsResponse => structuredClone(fixture('config_presets', 'listed'))
const fieldOf = (view: ConfigurationViewModel, key: string) =>
  view.groups.flatMap((g) => g.fields).find((f) => f.key === key)!

async function show(view: ConfigurationViewModel, routes: Routes = {}) {
  const fn = serve({
    'GET /config': json(body(view)),
    'GET /config/path-check': json({ field: 'x', feedback: null }),
    'GET /config/presets': json(presets()),
    ...routes,
  })
  const result = await renderWithData(<ConfigurationPage />)
  await screen.findByRole('button', { name: WORDS.apply })
  return { ...result, fetch: fn }
}

async function openLoad() {
  fireEvent.click(screen.getByRole('button', { name: WORDS.load }))
  return screen.findByRole('dialog', { name: WORDS.loadTitle })
}

async function openSave() {
  fireEvent.click(screen.getByRole('button', { name: WORDS.save }))
  return screen.findByRole('dialog', { name: WORDS.saveTitle })
}

/** The list item of the saved configuration whose label is `label`. */
function item(dialog: HTMLElement, label: string): HTMLElement {
  return within(dialog).getByText(label).closest('li') as HTMLElement
}

const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })

describe('PresetDialogs', () => {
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

  it('the preset list shows names and dates, never paths', async () => {
    const listed = presets()
    listed.presets[1].label = 'SENTINEL label'
    listed.presets[1].saved_at = 'SENTINEL date'
    // A field the API does not send; if it ever did, the page would not show it.
    ;(listed.presets[1] as unknown as Record<string, string>).path = '/SENTINEL/folder/Field kit.yaml'
    const answer = held(() => Response.json(listed))
    await show(viewOf('default'), { 'GET /config/presets': answer.handler })
    expect(screen.getByRole('button', { name: WORDS.load })).toHaveAttribute('title', WORDS.loadButtonTitle)
    const dialog = await openLoad()
    expect(within(dialog).getByText(WORDS.loadWaiting)).toBeInTheDocument()
    answer.release()
    const list = await within(dialog).findByRole('list', { name: OWN_WORDS.presetList })
    // Python's label (Last Session's own) and the date, in Dash's words.
    expect(within(list).getByText('Last Session (auto-saved)')).toBeInTheDocument()
    expect(within(list).queryByText('last-session')).toBeNull()
    expect(within(list).getByText('SENTINEL label')).toBeInTheDocument()
    expect(within(list).getByText(WORDS.created('SENTINEL date'))).toBeInTheDocument()
    expect(within(list).getAllByRole('listitem')).toHaveLength(3)
    expect(dialog.textContent).not.toContain('/SENTINEL/folder')
    expect(dialog.textContent).not.toContain('.yaml')
    // Each Load button is described by its configuration's name.
    expect(within(item(dialog, 'SENTINEL label')).getByRole('button', { name: WORDS.loadOne }))
      .toHaveAccessibleDescription('SENTINEL label')
    expect(await axeViolations(dialog)).toEqual([])
  })

  it("the list states Python's sentences: none saved, and a listing that failed", async () => {
    await show(viewOf('default'), { 'GET /config/presets': json({ presets: [], error: null }) })
    let dialog = await openLoad()
    expect(await within(dialog).findByText(WORDS.loadNone)).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.loadClose }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.loadTitle })).toBeNull())

    serve({
      'GET /config': json(body(viewOf('default'))),
      'GET /config/presets': json({ presets: [], error: 'SENTINEL listing failed' }),
    })
    dialog = await openLoad()
    expect(await within(dialog).findByText('SENTINEL listing failed')).toBeInTheDocument()
    expect(within(dialog).queryByText(WORDS.loadNone)).toBeNull()
  })

  it('Load sends the version and replaces the form with the answer', async () => {
    const view = viewOf('default')
    const loaded = viewOf('applied')
    loaded.version = 'boot-after-load'
    loaded.source_name = 'SENTINEL source'
    fieldOf(loaded, 'analysis_name').value_text = 'SENTINEL loaded name'
    const notice = { title: 'SENTINEL loaded title', message: 'SENTINEL loaded message', level: 'success' as const }
    const answer = held(() => Response.json(body(loaded, { notice })))
    const { fetch } = await show(view, { 'POST /config/presets/Field kit/load': answer.handler })
    const label = fieldOf(view, 'analysis_name').label
    fireEvent.change(screen.getByLabelText(label), { target: { value: 'an unsaved edit' } })
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()

    const dialog = await openLoad()
    await within(dialog).findByRole('list', { name: OWN_WORDS.presetList })
    fireEvent.click(within(item(dialog, 'Field kit')).getByRole('button', { name: WORDS.loadOne }))
    await waitFor(() => expect(requests(fetch, 'POST /config/presets/Field kit/load')).toHaveLength(1))
    const sent = requests(fetch, 'POST /config/presets/Field kit/load')[0]
    expect(sent.url.pathname).toBe('/api/v1/config/presets/Field%20kit/load')
    expect(sent.body).toEqual({ version: view.version })
    // While it is answered, every Load waits and so does the form.
    for (const b of within(dialog).getAllByRole('button', { name: WORDS.loadOne })) expect(b).toBeDisabled()
    expect(screen.getByLabelText(label)).toBeDisabled()

    answer.release()
    expect(await within(polite()).findByText(notice.message)).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.loadTitle })).toBeNull())
    expect(screen.getByLabelText(label)).toHaveValue('SENTINEL loaded name')
    expect(screen.queryByText(WORDS.modified)).toBeNull()
    expect(screen.getByText('SENTINEL source')).toBeInTheDocument()
  })

  it("a configuration no longer listed is stated with the server's sentence", async () => {
    const { fetch } = await show(viewOf('default'), {
      'POST /config/presets/Field kit/load': json({ detail: 'SENTINEL not found' }, 404),
    })
    const dialog = await openLoad()
    await within(dialog).findByRole('list', { name: OWN_WORDS.presetList })
    fireEvent.click(within(item(dialog, 'Field kit')).getByRole('button', { name: WORDS.loadOne }))
    expect(await within(screen.getByRole('alert', { name: OWN_WORDS.notices })).findByText('SENTINEL not found')).toBeInTheDocument()
    // The list is asked for again: the next opening names what is there.
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.loadTitle })).toBeNull())
    expect(requests(fetch, 'GET /config/presets')).toHaveLength(1)
    const again = await openLoad()
    await within(again).findByRole('list', { name: OWN_WORDS.presetList })
    expect(requests(fetch, 'GET /config/presets')).toHaveLength(2)
  })

  it('Delete is not offered for the last session', async () => {
    const deleted = { title: 'SENTINEL deleted title', message: 'SENTINEL deleted message', level: 'info' as const }
    const after = presets()
    after.presets = after.presets.filter((p) => p.name !== 'Field kit')
    let listing = presets()
    const { fetch } = await show(viewOf('default'), {
      'GET /config/presets': () => Response.json(listing),
      'DELETE /config/presets/Field kit': () => {
        listing = after
        return Response.json(body(viewOf('default'), { notice: deleted }))
      },
    })
    const dialog = await openLoad()
    await within(dialog).findByRole('list', { name: OWN_WORDS.presetList })
    const last = item(dialog, 'Last Session (auto-saved)')
    expect(within(last).getByRole('button', { name: WORDS.loadOne })).toBeInTheDocument()
    expect(within(last).queryByRole('button', { name: WORDS.deleteOne })).toBeNull()
    const kit = item(dialog, 'Field kit')
    const remove = within(kit).getByRole('button', { name: WORDS.deleteOne })
    expect(remove).toHaveAttribute('title', WORDS.deleteOne)
    expect(remove).toHaveAccessibleDescription('Field kit')

    fireEvent.click(remove)
    // Python's notice, in the dialog; the list is read again without the deleted one.
    expect(await within(dialog).findByText(deleted.message)).toBeInTheDocument()
    await waitFor(() => expect(within(dialog).queryByText('Field kit')).toBeNull())
    expect(requests(fetch, 'DELETE /config/presets/Field kit')).toHaveLength(1)
    expect(screen.getByRole('dialog', { name: WORDS.loadTitle })).toBeInTheDocument()
  })

  it("Save refuses a name with Python's sentence", async () => {
    const view = viewOf('default')
    const refusal = { title: 'Error', message: 'SENTINEL refused name', level: 'danger', fields: {} }
    const saved = { title: 'SENTINEL saved title', message: 'SENTINEL saved message', level: 'success' as const }
    const { fetch } = await show(view, {
      'POST /config/presets': (_url, init) => (JSON.parse(String(init.body)).name === 'last-session'
        ? Response.json({ epoch: 1, view: null, notice: null, refusal, stale: null }, { status: 409 })
        : Response.json(body(view, { notice: saved }))),
    })
    expect(screen.getByRole('button', { name: WORDS.save })).toHaveAttribute('title', WORDS.saveButtonTitle)
    const dialog = await openSave()
    const name = within(dialog).getByLabelText(WORDS.saveName) as HTMLInputElement
    // It starts with the configuration's run name, as Dash's does.
    expect(name).toHaveValue(fieldOf(view, 'analysis_name').value_text as string)
    expect(name).toHaveAttribute('placeholder', WORDS.savePlaceholder)

    fireEvent.change(name, { target: { value: 'last-session' } })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.saveConfirm }))
    expect(await within(dialog).findByText('SENTINEL refused name')).toBeInTheDocument()
    expect(name).toHaveAccessibleDescription(expect.stringContaining('SENTINEL refused name'))
    expect(name).toHaveAttribute('aria-invalid', 'true')
    expect(requests(fetch, 'POST /config/presets')[0].body).toEqual({ name: 'last-session' })
    // The dialog stays open with the name, and Save can be pressed again.
    expect(within(dialog).getByRole('button', { name: WORDS.saveConfirm })).toBeEnabled()

    fireEvent.change(name, { target: { value: 'Field kit 2' } })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.saveConfirm }))
    expect(await within(polite()).findByText(saved.message)).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.saveTitle })).toBeNull())
    expect(requests(fetch, 'POST /config/presets')[1].body).toEqual({ name: 'Field kit 2' })
    // Save leaves the form as it was.
    expect(screen.queryByText(WORDS.modified)).toBeNull()
  })

  it('a refused write in a dialog offers Reload only when the server says it can help', async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    await show(viewOf('default'), {
      'POST /config/presets': json({ detail: 'SENTINEL restart', code: 'restart', reload: true }, 403),
      'DELETE /config/presets/Field kit': json({ detail: 'SENTINEL loopback', code: 'loopback', reload: false }, 403),
    })
    const save = await openSave()
    fireEvent.click(within(save).getByRole('button', { name: WORDS.saveConfirm }))
    expect(await within(save).findByText('SENTINEL restart')).toBeInTheDocument()
    fireEvent.click(within(save).getByRole('button', { name: 'Reload' }))
    expect(reload).toHaveBeenCalledTimes(1)
    fireEvent.click(within(save).getByRole('button', { name: WORDS.saveCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.saveTitle })).toBeNull())

    const load = await openLoad()
    await within(load).findByRole('list', { name: OWN_WORDS.presetList })
    fireEvent.click(within(item(load, 'Field kit')).getByRole('button', { name: WORDS.deleteOne }))
    expect(await within(load).findByText('SENTINEL loopback')).toBeInTheDocument()
    expect(within(load).queryByRole('button', { name: 'Reload' })).toBeNull()
  })

  it('the Load dialog stays open while a Delete is answered, so its answer is not lost', async () => {
    const deleted = { title: 'SENTINEL deleted title', message: 'SENTINEL deleted message', level: 'info' as const }
    const answer = held(() => Response.json(body(viewOf('default'), { notice: deleted })))
    await show(viewOf('default'), { 'DELETE /config/presets/Field kit': answer.handler })
    const dialog = await openLoad()
    await within(dialog).findByRole('list', { name: OWN_WORDS.presetList })
    fireEvent.click(within(item(dialog, 'Field kit')).getByRole('button', { name: WORDS.deleteOne }))
    const close = within(dialog).getByRole('button', { name: WORDS.loadClose })
    await waitFor(() => expect(close).toBeDisabled())
    fireEvent.keyDown(dialog, { key: 'Escape' })
    expect(screen.getByRole('dialog', { name: WORDS.loadTitle })).toBeInTheDocument()
    answer.release()
    expect(await within(dialog).findByText(deleted.message)).toBeInTheDocument()
    expect(close).toBeEnabled()
  })
})
