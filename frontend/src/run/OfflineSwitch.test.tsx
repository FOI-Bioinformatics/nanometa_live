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
import { OfflineSwitch } from './OfflineSwitch'
import { OWN_WORDS, WORDS } from './words'

const status = (offline: boolean): RunStatusResponse => ({ ...structuredClone(fixture('run_status', 'standby')), offline })
const answer = (): ConfigurationResponse => structuredClone(fixture('configuration', 'offline'))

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
    await renderWithData(<OfflineSwitch />)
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
    await renderWithData(<OfflineSwitch />)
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
})
