import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigurationResponse, ConfigurationViewModel } from '../api/client'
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

async function show(view: ConfigurationViewModel, routes: Routes = {}) {
  const fn = serve({ 'GET /config': json(body(view)), 'GET /config/path-check': json({ field: 'x', feedback: null }), ...routes })
  const result = await renderWithData(<ConfigurationPage />)
  await screen.findByRole('button', { name: WORDS.apply })
  return { ...result, fetch: fn }
}

const polite = () => screen.getByRole('status', { name: OWN_WORDS.notices })

describe('ResetDialog', () => {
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

  it("Reset asks with Dash's words and sends the version", async () => {
    const view = viewOf('default')
    const after = viewOf('applied')
    after.version = 'boot-after-reset'
    after.groups.flatMap((g) => g.fields).find((f) => f.key === 'analysis_name')!.value_text = 'SENTINEL after reset'
    const notice = { title: 'SENTINEL reset title', message: 'SENTINEL reset message', level: 'success' as const }
    const answer = held(() => Response.json(body(after, { notice })))
    const { fetch } = await show(view, { 'POST /config/reset': answer.handler })
    // An unsaved edit: Reset discards it, and Modified goes with it.
    const name = (view.groups.flatMap((g) => g.fields).find((f) => f.key === 'analysis_name'))!
    fireEvent.change(screen.getByLabelText(name.label), { target: { value: 'edited name' } })
    expect(screen.getByText(WORDS.modified)).toBeInTheDocument()

    // The button carries Dash's tooltip; the dialog Dash's words.
    const reset = screen.getByRole('button', { name: WORDS.reset })
    expect(reset).toHaveAttribute('title', WORDS.resetTitle)
    fireEvent.click(reset)
    const dialog = await screen.findByRole('dialog', { name: WORDS.resetQuestion })
    expect(within(dialog).getByText(WORDS.resetWarning)).toBeInTheDocument()
    expect(within(dialog).getByText(WORDS.resetPresets)).toBeInTheDocument()

    // Cancel sends nothing.
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.resetCancel }))
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.resetQuestion })).toBeNull())
    expect(requests(fetch, 'POST /config/reset')).toHaveLength(0)

    // Reset to Defaults sends the version of the configuration the page shows.
    fireEvent.click(screen.getByRole('button', { name: WORDS.reset }))
    const again = await screen.findByRole('dialog', { name: WORDS.resetQuestion })
    fireEvent.click(within(again).getByRole('button', { name: WORDS.resetConfirm }))
    await waitFor(() => expect(requests(fetch, 'POST /config/reset')).toHaveLength(1))
    expect(requests(fetch, 'POST /config/reset')[0].body).toEqual({ version: view.version })
    // While it is answered, both buttons and the form wait.
    expect(within(again).getByRole('button', { name: WORDS.resetConfirm })).toBeDisabled()
    expect(within(again).getByRole('button', { name: WORDS.resetCancel })).toBeDisabled()
    expect(screen.getByLabelText(name.label)).toBeDisabled()

    answer.release()
    // The answer's view replaces the form, the draft goes, Python's notice is shown.
    expect(await within(polite()).findByText(notice.message)).toBeInTheDocument()
    expect(within(polite()).getByText(notice.title)).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole('dialog', { name: WORDS.resetQuestion })).toBeNull())
    expect(screen.queryByText(WORDS.modified)).toBeNull()
    expect(screen.getByLabelText(name.label)).toHaveValue('SENTINEL after reset')
    expect(screen.getByLabelText(name.label)).toBeEnabled()
    expect(screen.getByRole('button', { name: WORDS.reset })).toBeEnabled()
  })

  it('a stale Reset shows the current values and the stale sentence', async () => {
    const view = viewOf('default')
    const stale = structuredClone(fixture('configuration', 'stale'))
    stale.stale!.message = 'SENTINEL stale message'
    stale.stale!.view.version = 'boot-changed-elsewhere'
    stale.stale!.view.groups.flatMap((g) => g.fields).find((f) => f.key === 'analysis_name')!.value_text = 'SENTINEL current value'
    const { fetch } = await show(view, { 'POST /config/reset': json(stale, 409) })
    const label = view.groups.flatMap((g) => g.fields).find((f) => f.key === 'analysis_name')!.label
    fireEvent.change(screen.getByLabelText(label), { target: { value: 'an unsaved edit' } })
    fireEvent.click(screen.getByRole('button', { name: WORDS.reset }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.resetQuestion })
    fireEvent.click(within(dialog).getByRole('button', { name: WORDS.resetConfirm }))
    expect(await within(screen.getByRole('alert', { name: OWN_WORDS.notices })).findByText('SENTINEL stale message')).toBeInTheDocument()
    expect(requests(fetch, 'POST /config/reset')).toHaveLength(1)
    // The stale answer's view, the current one, replaces the form; the edit goes with the draft.
    expect(screen.getByLabelText(label)).toHaveValue('SENTINEL current value')
    expect(screen.queryByText(WORDS.modified)).toBeNull()
  })
})
