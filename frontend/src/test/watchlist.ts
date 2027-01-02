// The Watchlist page as its tests open it: the shell's routes, the page's
// answer and the page drawn at /v2/watchlist.

import { act, screen, within } from '@testing-library/react'
import { vi } from 'vitest'

import type { JobView, WatchlistResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from './fixtures'
import { renderApp } from './render'
import { json, serve, type Routes } from './serve'
import { FakeEventSource } from './streamFakes'

/** A fresh copy of one Watchlist page fixture. */
export const watchlistView = (name: string): WatchlistResponse => structuredClone(fixture('watchlist', name))

/** A job fixture under another id, so that two jobs of one test keep their own records. */
export function jobAs(name: string, id: string): JobView {
  return { ...(structuredClone(fixture('jobs', name)) as JobView), id }
}

/** The shell's routes and `extra`, by "METHOD /path". */
export function watchlistShell(extra: Routes): Routes {
  return {
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    // The page looks for its own running jobs when it opens: none by default.
    'GET /jobs': json({ jobs: [] }),
    ...extra,
  }
}

export const watchlistMain = () => screen.getByRole('main')

/** The page drawn from `body` (and `extra` routes), once its table is there. */
export async function showWatchlist(body: WatchlistResponse, extra: Routes = {}) {
  const fetch = serve(watchlistShell({ 'GET /watchlist': json(body), ...extra }))
  const result = await renderApp({ url: '/watchlist' })
  await within(watchlistMain()).findByRole('table', { name: 'Monitored Pathogens' })
  return { ...result, fetch }
}

/** Deliver one stream event of `type` and let the page answer it. */
export async function emitEvent(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}
