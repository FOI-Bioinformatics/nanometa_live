import { QueryClient } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { json, requests, serve } from '../test/serve'
import type { JobView } from './client'
import { watchJobEnds } from './jobEnds'
import { PAGE_CHANGING_KINDS, PAGE_JOB_KINDS } from './jobKinds'
import { keys } from './keys'

const ended = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })

function client() {
  return new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } })
}

const isStale = (qc: QueryClient, key: readonly unknown[]) => qc.getQueryState(key)?.isInvalidated === true

describe('watchJobEnds', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('reads GET /jobs only while a Preparation or Watchlist query is held', async () => {
    const fetch = serve({ 'GET /jobs': json({ jobs: [ended('genome_download_done', 'g1')] }) })
    const qc = client()
    qc.setQueryData(keys.runStatus, {})
    await watchJobEnds(qc)()
    expect(requests(fetch, 'GET /jobs')).toHaveLength(0)
  })

  it('marks both pages stale after a job of a kind that changes them, once per job', async () => {
    let jobs: JobView[] = [ended('watchlist_lookup_done', 'l1'), ended('export_done', 'e1')]
    serve({ 'GET /jobs': () => Response.json({ jobs }) })
    const qc = client()
    const page = keys.preparation('')
    const list = keys.watchlistListEntries('bioshield')
    const reset = () => {
      qc.setQueryData(page, {})
      qc.setQueryData(list, {})
    }
    reset()
    const onJobDone = watchJobEnds(qc)
    await onJobDone()
    expect(isStale(qc, page)).toBe(false)
    expect(isStale(qc, list)).toBe(false)

    jobs = [...jobs, ended('genome_import_done', 'i1')]
    await onJobDone()
    expect(isStale(qc, page)).toBe(true)
    expect(isStale(qc, list)).toBe(true)

    // The same ended job is not counted twice.
    reset()
    await onJobDone()
    expect(isStale(qc, page)).toBe(false)
  })

  it('marks both pages stale when GET /jobs cannot be read', async () => {
    serve({})
    const qc = client()
    qc.setQueryData(keys.watchlist(''), {})
    await watchJobEnds(qc)()
    expect(isStale(qc, keys.watchlist(''))).toBe(true)
  })

  it('every changing kind is a page kind, and a lookup is not a changing kind', () => {
    for (const kind of PAGE_CHANGING_KINDS) expect(PAGE_JOB_KINDS as readonly string[]).toContain(kind)
    expect(PAGE_CHANGING_KINDS.has('watchlist_lookup')).toBe(false)
    expect(PAGE_CHANGING_KINDS.has('export')).toBe(false)
  })
})
