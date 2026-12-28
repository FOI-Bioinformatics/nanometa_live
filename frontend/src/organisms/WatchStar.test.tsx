import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { OrganismsResponse } from '../api/client'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { held, json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const one = fixture('organisms', 'one_sample') as OrganismsResponse
const WATCHED = one.view.watched[0]
const ROW = one.view.rows.find((r) => r.rank === 'S' && !r.watched)!
const ENTRIES = 'PUT /watchlist/entries/enabled'
const ROW_ROUTE = `PUT /organisms/${ROW.taxid}/watched`
const READ = 'GET /samples/barcode03/organisms'

/** The sample's page after the row was put on the watchlist. */
function withRowWatched(): OrganismsResponse {
  const body = structuredClone(one)
  body.view.watched.push({
    ...WATCHED, name: ROW.name, counted_taxid: ROW.taxid, taxid: ROW.taxid, entry_key: ROW.taxid, entry_id: 'id-of-row',
    threat_label: 'MODERATE',
  })
  body.view.rows = body.view.rows.map((r) => (r.taxid === ROW.taxid ? { ...r, watched: true } : r))
  return body
}

function withoutWatched(): OrganismsResponse {
  const body = structuredClone(one)
  body.view.watched = body.view.watched.filter((w) => w.entry_id !== WATCHED.entry_id)
  body.view.rows = body.view.rows.map((r) => (r.taxid === WATCHED.counted_taxid ? { ...r, watched: false } : r))
  return body
}

function server(extra: Routes = {}) {
  const now = { organisms: one }
  const fetch = serve({
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    'GET /jobs': json({ jobs: [] }),
    'GET /validation/on-demand': json(fixture('on_demand', 'available')),
    [READ]: () => Response.json(now.organisms),
    ...extra,
  })
  return { now, fetch }
}

const main = () => screen.getByRole('main')
const card = (name: string) => within(main()).getByRole('listitem', { name })
const star = (name: string) => within(card(name)).queryByRole('button', { name: `${WORDS.watch} ${name}` })
const polite = () => screen.getByRole('status', { name: OWN_WORDS.watchNotices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.watchNotices })

async function organisms() {
  const shown = await renderApp({ url: '/organisms?sample=barcode03' })
  await within(main()).findByRole('listitem', { name: WATCHED.name })
  return shown
}

describe('WatchStar', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('is a toggle button named for its organism', async () => {
    server()
    await organisms()
    const on = star(WATCHED.name)!
    expect(on).toHaveAccessibleName(`${WORDS.watch} ${WATCHED.name}`)
    expect(on).toHaveAttribute('aria-pressed', 'true')
    // The name and the word stay: aria-pressed alone carries the state.
    expect(on.textContent).toBe(WORDS.watch)
    const off = star(ROW.name)!
    expect(off).toHaveAccessibleName(`${WORDS.watch} ${ROW.name}`)
    expect(off).toHaveAttribute('aria-pressed', 'false')
    // One element: the page holds some hundred and thirty cards (its element budget).
    expect(on.childElementCount).toBe(0)
    expect(card(WATCHED.name).querySelectorAll('[data-star]')).toHaveLength(1)
    // No colour of its own: red and green have a meaning on this page.
    for (const button of [on, off]) expect(button.getAttribute('style')).toBeNull()
    expect(await axeViolations(main())).toEqual([])
  })

  it('the star sends the state it asks for', async () => {
    const answer = held(() => Response.json({ version: 'b-2', sentence: `Added: ${ROW.name}`, changed: true }))
    const { now, fetch } = server({ [ROW_ROUTE]: answer.handler })
    await organisms()
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(requests(fetch, ROW_ROUTE)).toHaveLength(1))
    expect(requests(fetch, ROW_ROUTE)[0].body).toEqual({ sample: 'barcode03', watched: true })
    // Every star waits for the answer and for what the server then holds.
    expect(star(ROW.name)).toBeDisabled()
    expect(star(WATCHED.name)).toBeDisabled()
    expect(star(ROW.name)).toHaveAttribute('aria-pressed', 'false')
    now.organisms = withRowWatched()
    answer.release()
    await waitFor(() => expect(star(ROW.name)).toHaveAttribute('aria-pressed', 'true'))
    await waitFor(() => expect(star(ROW.name)).toBeEnabled())
    expect(polite()).toHaveTextContent(`Added: ${ROW.name}`)
    expect(screen.getAllByText(`Added: ${ROW.name}`)).toHaveLength(1)
    // The card went to the watched section with the focus on its star.
    expect(star(ROW.name)).toHaveFocus()
    expect(requests(fetch, ENTRIES)).toHaveLength(0)
  })

  it('for all samples together it sends no sample', async () => {
    const { fetch } = server({
      'GET /organisms': json(one), [ROW_ROUTE]: json({ version: 'b-2', sentence: 'Added.', changed: true }),
    })
    await renderApp({ url: '/organisms' })
    await within(main()).findByRole('listitem', { name: ROW.name })
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(requests(fetch, ROW_ROUTE)[0]?.body).toEqual({ sample: null, watched: true }))
  })

  it("a watched card's star switches its entry", async () => {
    const { now, fetch } = server({
      [ENTRIES]: () => {
        now.organisms = withoutWatched()
        return Response.json({ version: 'b-2', sentence: `${WATCHED.name} is off.`, changed: true })
      },
    })
    await organisms()
    await userEvent.click(star(WATCHED.name)!)
    await waitFor(() => expect(polite()).toHaveTextContent(`${WATCHED.name} is off.`))
    expect(requests(fetch, ENTRIES).map((r) => r.body)).toEqual([{ entry_ids: [WATCHED.entry_id], enabled: false, confirmed: false }])
    await waitFor(() => expect(star(WATCHED.name)).toHaveAttribute('aria-pressed', 'false'))
    await waitFor(() => expect(star(WATCHED.name)).toHaveFocus())
  })

  describe('of an organism with a present alert', () => {
    const asked = fixture('watchlist_refusal', 'confirm_alert')
    const gone = fixture('watchlist_changed', 'alert_gone')
    const dialog = () => screen.findByRole('dialog', { name: asked.title })
    const answer = async (name: string) => userEvent.click(within(await dialog()).getByRole('button', { name }))

    /** The server asks until the request is confirmed. */
    function asking() {
      const { now, fetch } = server({
        [ENTRIES]: (_url, init) => {
          if (JSON.parse(String(init.body)).confirmed !== true) return Response.json(asked, { status: 409 })
          now.organisms = withoutWatched()
          return Response.json(gone)
        },
      })
      return { now, fetch }
    }

    it('asks first, with the focus on Keep watching', async () => {
      const { fetch } = asking()
      await organisms()
      const before = requests(fetch, READ).length
      await userEvent.click(star(WATCHED.name)!)
      expect(await dialog()).toHaveTextContent(asked.detail)
      await waitFor(() => expect(screen.getByRole('button', { name: WORDS.keepWatching })).toHaveFocus())
      // A question is not an answer: nothing is announced and nothing is read again.
      expect(document.querySelector('[data-watch-notices]')).toHaveTextContent('')
      expect(requests(fetch, READ)).toHaveLength(before)
      expect(requests(fetch, ENTRIES).map((r) => r.body)).toEqual([
        { entry_ids: [WATCHED.entry_id], enabled: false, confirmed: false }])
      expect(await axeViolations(await dialog())).toEqual([])
    })

    it.each(['button', 'Escape'])('Keep watching (%s) changes nothing and gives the focus back', async (way) => {
      const { fetch } = asking()
      await organisms()
      await userEvent.click(star(WATCHED.name)!)
      await dialog()
      await waitFor(() => expect(screen.getByRole('button', { name: WORDS.keepWatching })).toHaveFocus())
      if (way === 'button') await answer(WORDS.keepWatching)
      else await userEvent.keyboard('{Escape}')
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
      await waitFor(() => expect(star(WATCHED.name)).toHaveFocus())
      expect(star(WATCHED.name)).toHaveAttribute('aria-pressed', 'true')
      expect(star(WATCHED.name)).toBeEnabled()
      expect(requests(fetch, ENTRIES)).toHaveLength(1)
      // The same press asks again.
      await userEvent.click(star(WATCHED.name)!)
      await dialog()
    })

    it('Switch off confirms it, and the answer says that the alert ends', async () => {
      const { fetch } = asking()
      await organisms()
      await userEvent.click(star(WATCHED.name)!)
      await answer(WORDS.switchOff)
      await waitFor(() => expect(polite()).toHaveTextContent(gone.sentence))
      expect(screen.queryByRole('dialog')).toBeNull()
      expect(requests(fetch, ENTRIES).map((r) => r.body)).toMatchObject([{ confirmed: false }, { confirmed: true }])
      await waitFor(() => expect(star(WATCHED.name)).toHaveAttribute('aria-pressed', 'false'))
      await waitFor(() => expect(star(WATCHED.name)).toHaveFocus())
    })
  })

  it('when the card goes, the focus goes to the answer, never to another organism', async () => {
    // Two entries counted under one number: the one left on is another organism.
    const pair = structuredClone(one)
    pair.view.watched.push({ ...WATCHED, name: 'Francisella novicida', entry_id: 'id-of-the-other', entry_key: 99 })
    const { now } = server({
      [ENTRIES]: () => {
        now.organisms = structuredClone(pair)
        now.organisms.view.watched = now.organisms.view.watched.filter((w) => w.entry_id !== WATCHED.entry_id)
        return Response.json({ version: 'b-2', sentence: `${WATCHED.name} is off.`, changed: true })
      },
    })
    now.organisms = pair
    await organisms()
    await userEvent.click(star(WATCHED.name)!)
    await waitFor(() => expect(within(main()).queryByRole('listitem', { name: WATCHED.name })).toBeNull())
    await waitFor(() => expect(within(polite()).getByRole('button', { name: RUN_WORDS.dismiss })).toHaveFocus())
    expect(star('Francisella novicida')).toHaveAttribute('aria-pressed', 'true')
  })

  it('a watched card without an entry has no star to press', async () => {
    const { now } = server()
    now.organisms = structuredClone(one)
    now.organisms.view.watched[0].entry_id = null
    await organisms()
    expect(star(WATCHED.name)).toBeNull()
    expect(card(WATCHED.name).querySelector('[data-star]')).not.toBeNull()
  })

  it('a row above species rank has no star', async () => {
    const { now } = server()
    now.organisms = structuredClone(one)
    now.organisms.view.rows.find((r) => r.taxid === ROW.taxid)!.rank = 'G'
    await organisms()
    expect(star(ROW.name)).toBeNull()
    expect(star(WATCHED.name)).not.toBeNull()
  })

  it('an answer that changed nothing is told apart from a change', async () => {
    const answer = { version: 'b-1', sentence: 'SENTINEL already', changed: false }
    server({ [ROW_ROUTE]: () => Response.json(answer) })
    await organisms()
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(polite()).toHaveTextContent('SENTINEL already'))
    expect(polite().querySelector('.tabler-icon-info-circle')).not.toBeNull()
    answer.changed = true
    await waitFor(() => expect(star(ROW.name)).toBeEnabled())
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(polite().querySelector('.tabler-icon-circle-check')).not.toBeNull())
  })

  it('a refusal says why, keeps the state and reads the page again', async () => {
    const refusal = { code: 'invalid', title: 'Watchlist not changed', detail: 'SENTINEL not in the results', current: null }
    const { fetch } = server({ [ROW_ROUTE]: json(refusal, 409) })
    await organisms()
    const before = requests(fetch, READ).length
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(assertive()).toHaveTextContent('SENTINEL not in the results'))
    expect(assertive()).toHaveTextContent('Watchlist not changed')
    await waitFor(() => expect(requests(fetch, READ).length).toBeGreaterThan(before))
    await waitFor(() => expect(star(ROW.name)).toBeEnabled())
    expect(star(ROW.name)).toHaveAttribute('aria-pressed', 'false')
    expect(star(ROW.name)).toHaveFocus()
    await userEvent.click(within(assertive()).getByRole('button', { name: RUN_WORDS.dismiss }))
    expect(assertive()).toBeEmptyDOMElement()
  })

  it("a 403 shows the server's sentence, with Reload only when it can help", async () => {
    const reload = vi.spyOn(page, 'reload').mockImplementation(() => {})
    let denied = { detail: 'SENTINEL only on the machine', code: 'loopback', reload: false }
    server({ [ROW_ROUTE]: () => Response.json(denied, { status: 403 }) })
    await organisms()
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(assertive()).toHaveTextContent('SENTINEL only on the machine'))
    expect(within(assertive()).queryByRole('button', { name: RUN_WORDS.reload })).toBeNull()
    denied = { detail: 'SENTINEL restarted', code: 'restart', reload: true }
    await waitFor(() => expect(star(ROW.name)).toBeEnabled())
    await userEvent.click(star(ROW.name)!)
    await userEvent.click(await within(assertive()).findByRole('button', { name: RUN_WORDS.reload }))
    expect(reload).toHaveBeenCalledOnce()
  })

  it('a request without an answer says so and reads the page again', async () => {
    const { fetch } = server({ [ROW_ROUTE]: () => Promise.reject(new TypeError('network')) })
    await organisms()
    const before = requests(fetch, READ).length
    await userEvent.click(star(ROW.name)!)
    await waitFor(() => expect(assertive()).toHaveTextContent(OWN_WORDS.watchFailed))
    await waitFor(() => expect(requests(fetch, READ).length).toBeGreaterThan(before))
    await waitFor(() => expect(star(ROW.name)).toBeEnabled())
  })

  it("another page's change reaches the stars by config.changed", async () => {
    const { now } = server()
    await organisms()
    now.organisms = withRowWatched()
    await act(async () => {
      FakeEventSource.instances[0].emit('config.changed')
      await Promise.resolve()
    })
    await waitFor(() => expect(star(ROW.name)).toHaveAttribute('aria-pressed', 'true'))
    expect(polite()).toBeEmptyDOMElement()
  })
})
