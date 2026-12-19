import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigurationResponse, RunStatusResponse } from '../api/client'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { held, requests, serve } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConfigurationPage } from '../configuration/ConfigurationPage'
import { OWN_WORDS as CONFIG_WORDS, WORDS as CONFIG_LABELS } from '../configuration/words'
import { page } from './context'
import { OfflineProvider } from './OfflineProvider'
import { OfflineNotices, OfflineSwitch } from './OfflineSwitch'
import { OWN_WORDS, WORDS } from './words'

const status = (offline: boolean): RunStatusResponse => ({ ...structuredClone(fixture('run_status', 'standby')), offline })
const answer = (): ConfigurationResponse => structuredClone(fixture('configuration', 'offline'))

/** The switch and its notices, as the shell holds them. */
const renderSwitch = () => renderWithData(<OfflineProvider><OfflineSwitch /><OfflineNotices /></OfflineProvider>)
const control = () => screen.getByRole('switch', { name: WORDS.offlineLabel })
const polite = () => screen.getByRole('status', { name: OWN_WORDS.offlineNotices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.offlineNotices })

describe('OfflineSwitch', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("the offline switch in the header shows the mode from the run status and Python's notice when changed", async () => {
    let offline = false
    const changed = answer()
    changed.notice = { title: 'SENTINEL offline title', message: 'SENTINEL offline message', level: 'info' }
    const put = held(() => {
      offline = true
      return Response.json(changed)
    })
    const fn = serve({ 'GET /run/status': () => Response.json(status(offline)), 'PUT /config/offline': put.handler })
    await renderSwitch()
    // The mode is the run status's: off, and no OFFLINE badge.
    await waitFor(() => expect(control()).not.toBeChecked())
    expect(control()).toHaveAttribute('title', WORDS.offlineTitle)
    expect(control()).toHaveAccessibleDescription(WORDS.offlineHelp)
    expect(screen.queryByText(WORDS.offlineBadge)).toBeNull()

    fireEvent.click(control())
    await waitFor(() => expect(requests(fn, 'PUT /config/offline')).toHaveLength(1))
    expect(requests(fn, 'PUT /config/offline')[0].body).toEqual({ offline: true })
    // While it is answered the switch waits.
    expect(control()).toBeDisabled()

    put.release()
    expect(await within(polite()).findByText('SENTINEL offline message')).toBeInTheDocument()
    expect(within(polite()).getByText('SENTINEL offline title')).toBeInTheDocument()
    await waitFor(() => expect(control()).toBeChecked())
    expect(control()).toBeEnabled()
    expect(screen.getByText(WORDS.offlineBadge)).toBeInTheDocument()

    // A change made elsewhere reaches the switch through the run status.
    offline = false
    FakeEventSource.instances[0].emit('config.changed')
    await waitFor(() => expect(control()).not.toBeChecked())
    expect(await axeViolations(document.body)).toEqual([])
  })

  it('a switch already in that mode states nothing, and a refusal is stated', async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    // The server already held offline mode on: no notice, and its view says on.
    const same = answer()
    same.notice = null
    let offline = false
    let next: () => Response = () => {
      offline = true
      return Response.json(same)
    }
    serve({ 'GET /run/status': () => Response.json(status(offline)), 'PUT /config/offline': () => next() })
    await renderSwitch()
    await waitFor(() => expect(control()).toBeEnabled())
    fireEvent.click(control())
    await waitFor(() => expect(control()).toBeChecked())
    expect(control()).toBeEnabled()
    expect(polite()).toBeEmptyDOMElement()
    expect(assertive()).toBeEmptyDOMElement()

    next = () => Response.json({ detail: 'SENTINEL refused', code: 'restart', reload: true }, { status: 403 })
    fireEvent.click(control())
    expect(await within(assertive()).findByText('SENTINEL refused')).toBeInTheDocument()
    fireEvent.click(within(assertive()).getByRole('button', { name: 'Reload' }))
    expect(reload).toHaveBeenCalledTimes(1)
    // The switch stays at the mode the server holds.
    expect(control()).toBeChecked()
    expect(control()).toBeEnabled()
  })

  it('the Configuration page states the mode it holds and points to the switch in the header', async () => {
    for (const offline of [true, false]) {
      const view = { ...structuredClone(fixture('configuration', 'default')).view!, offline }
      serve({
        'GET /config': () => Response.json({ epoch: 1, view, notice: null, refusal: null, stale: null }),
        'GET /config/path-check': () => Response.json({ field: 'x', feedback: null }),
      })
      const { unmount } = await renderWithData(<ConfigurationPage />)
      await screen.findByRole('button', { name: CONFIG_LABELS.apply })
      expect(screen.getByText(offline ? CONFIG_WORDS.offlineOn : CONFIG_WORDS.offlineOff)).toBeInTheDocument()
      expect(screen.queryByText(offline ? CONFIG_WORDS.offlineOff : CONFIG_WORDS.offlineOn)).toBeNull()
      unmount()
    }
  })

  it("a refusal (409) is stated with Python's words and the switch keeps the server's mode", async () => {
    const refusal = { title: 'SENTINEL refusal title', message: 'SENTINEL refusal message', level: 'danger' as const, fields: {} }
    serve({
      'GET /run/status': () => Response.json(status(false)),
      'PUT /config/offline': () => Response.json({ epoch: 1, view: null, notice: null, refusal, stale: null }, { status: 409 }),
    })
    await renderSwitch()
    await waitFor(() => expect(control()).toBeEnabled())
    fireEvent.click(control())
    expect(await within(assertive()).findByText('SENTINEL refusal message')).toBeInTheDocument()
    expect(within(assertive()).getByText('SENTINEL refusal title')).toBeInTheDocument()
    await waitFor(() => expect(control()).toBeEnabled())
    expect(control()).not.toBeChecked()
  })

  it('a status read that started before the switch was answered cannot put the earlier mode back (F-m3)', async () => {
    let offline = false
    let calls = 0
    const slow = held(() => Response.json(status(false)))
    const fn = serve({
      'GET /run/status': (url, init) => {
        calls += 1
        // The second read is the slow one, started before the switch is answered.
        return calls === 2 ? slow.handler(url, init) : Response.json(status(offline))
      },
      'PUT /config/offline': () => {
        offline = true
        return Response.json(answer())
      },
    })
    await renderSwitch()
    await waitFor(() => expect(control()).not.toBeChecked())
    FakeEventSource.instances[0].emit('run.status')
    await waitFor(() => expect(calls).toBe(2))
    fireEvent.click(control())
    await waitFor(() => expect(requests(fn, 'PUT /config/offline')).toHaveLength(1))
    await waitFor(() => expect(control()).toBeEnabled())
    slow.release()
    await vi.advanceTimersByTimeAsync(20)
    await waitFor(() => expect(control()).toBeChecked())
    expect(control()).toBeChecked()
  })
})
