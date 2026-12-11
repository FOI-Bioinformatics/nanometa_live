import { QueryClient } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { json, requests, serve } from '../test/serve'
import { api, type JobView } from './client'
import { watchJobEnds } from './jobEnds'
import { CONFIGURATION_CHANGING_KINDS, DEPLOYMENT_KINDS, PAGE_CHANGING_KINDS, PAGE_JOB_KINDS, VALIDATION_KINDS } from './jobKinds'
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

  it('reads GET /jobs afresh when an earlier read is still in flight', async () => {
    // An export ends, a list read starts; a genome download then ends before
    // that read answers. The download's end is read by a request of its own,
    // never the earlier one, which predates it.
    let jobs: JobView[] = [ended('export_done', 'e1')]
    let first = true
    let release = () => {}
    const waiting = new Promise<void>((resolve) => { release = resolve })
    serve({
      'GET /jobs': async () => {
        const answer = Response.json({ jobs })
        if (first) {
          first = false
          await waiting
        }
        return answer
      },
    })
    const qc = client()
    const page = keys.preparation('')
    qc.setQueryData(page, {})
    const inFlight = qc.fetchQuery({ queryKey: keys.jobs, queryFn: api.jobs, staleTime: 0, retry: false })
    jobs = [...jobs, ended('genome_download_done', 'g1')]
    const done = watchJobEnds(qc)()
    release()
    await Promise.all([done, inFlight])
    expect(isStale(qc, page)).toBe(true)
  })

  it('marks both pages stale when GET /jobs cannot be read', async () => {
    serve({})
    const qc = client()
    qc.setQueryData(keys.watchlist(''), {})
    await watchJobEnds(qc)()
    expect(isStale(qc, keys.watchlist(''))).toBe(true)
  })

  it('a bundle export or verification marks the Deployment page stale and no other; an import marks the Configuration, Preparation and Watchlist pages too', async () => {
    let jobs: JobView[] = [ended('bundle_export_written', 'b1'), ended('bundle_verify_safe', 'b2')]
    serve({ 'GET /jobs': () => Response.json({ jobs }) })
    const qc = client()
    const pages = [keys.deployment, keys.config, keys.preparation(''), keys.watchlist('')]
    const reset = () => { for (const key of pages) qc.setQueryData(key, {}) }
    reset()
    const onJobDone = watchJobEnds(qc)
    await onJobDone()
    expect(pages.map((key) => isStale(qc, key))).toEqual([true, false, false, false])

    reset()
    jobs = [...jobs, ended('bundle_import_done', 'b3')]
    await onJobDone()
    expect(pages.map((key) => isStale(qc, key))).toEqual([true, true, true, true])
  })

  it('an on-demand validation marks the Organisms and Validation pages, the alerts and the pages that count genomes stale', async () => {
    let jobs: JobView[] = []
    serve({ 'GET /jobs': () => Response.json({ jobs }) })
    const qc = client()
    const changed = [keys.organisms('barcode01'), keys.validation(undefined, ''), keys.alerts, keys.reportAll,
      keys.validationCoverageDetail('barcode01', 263, ''), keys.preparation(''), keys.watchlist('')]
    const others = [keys.deployment, keys.config, keys.qcTable]
    for (const key of [...changed, ...others]) qc.setQueryData(key, {})
    const onJobDone = watchJobEnds(qc)
    await onJobDone()
    expect(changed.some((key) => isStale(qc, key))).toBe(false)
    jobs = [ended('on_demand_done', 'v1')]
    await onJobDone()
    expect(changed.map((key) => isStale(qc, key))).toEqual(changed.map(() => true))
    expect(others.map((key) => isStale(qc, key))).toEqual(others.map(() => false))
  })

  it('reads GET /jobs while only the Organisms page is held', async () => {
    const fetch = serve({ 'GET /jobs': json({ jobs: [] }) })
    const qc = client()
    qc.setQueryData(keys.organisms(undefined), {})
    await watchJobEnds(qc)()
    expect(requests(fetch, 'GET /jobs')).toHaveLength(1)
  })

  it('reads GET /jobs while only the Deployment page is held', async () => {
    const fetch = serve({ 'GET /jobs': json({ jobs: [] }) })
    const qc = client()
    qc.setQueryData(keys.deployment, {})
    await watchJobEnds(qc)()
    expect(requests(fetch, 'GET /jobs')).toHaveLength(1)
  })

  it('every changing kind is a page kind, and a lookup is not a changing kind', () => {
    for (const kind of [...PAGE_CHANGING_KINDS, ...CONFIGURATION_CHANGING_KINDS, ...DEPLOYMENT_KINDS, ...VALIDATION_KINDS]) {
      expect(PAGE_JOB_KINDS as readonly string[]).toContain(kind)
    }
    expect(PAGE_CHANGING_KINDS.has('watchlist_lookup')).toBe(false)
    expect(PAGE_CHANGING_KINDS.has('export')).toBe(false)
  })
})
