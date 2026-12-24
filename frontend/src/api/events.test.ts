import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  FakeBroadcastChannel,
  FakeEventSource,
  flushMicrotasks,
  installStreamFakes,
  type StreamFakes,
  uninstallStreamFakes,
} from '../test/streamFakes'
import { keys } from './keys'
import { EVENT_TYPES, INVALIDATES, openStream, POLL_INTERVAL_MS, STREAM_NAME, STREAM_URL } from './events'

describe('openStream', () => {
  let fakes: StreamFakes
  beforeEach(() => {
    fakes = installStreamFakes()
  })
  afterEach(() => uninstallStreamFakes())

  it('the lock holder opens one EventSource and posts each type string on the channel', async () => {
    const stream = openStream(() => {})
    await flushMicrotasks()
    expect(stream.mode).toBe('shared')
    expect(FakeEventSource.instances).toHaveLength(1)
    expect(FakeEventSource.instances[0].url).toBe(STREAM_URL)
    expect(fakes.locks.isHeld(STREAM_NAME)).toBe(true)

    // A bare channel on the same name stands in for a Dash tab.
    const posted: unknown[] = []
    const listener = new FakeBroadcastChannel(STREAM_NAME)
    listener.onmessage = (e) => posted.push(e.data)
    for (const type of EVENT_TYPES) FakeEventSource.instances[0].emit(type, '{"epoch": 3}')
    await flushMicrotasks()
    expect(posted).toEqual([...EVENT_TYPES])
    stream.close()
  })

  it('the holder delivers to its own handler, since the channel does not echo', async () => {
    const seen: string[] = []
    const stream = openStream((t) => seen.push(t))
    await flushMicrotasks()
    FakeEventSource.instances[0].emit('verdict.changed')
    await flushMicrotasks()
    expect(seen).toEqual(['verdict.changed'])
    stream.close()
  })

  it('a second tab opens no EventSource and receives from the channel', async () => {
    const first: string[] = []
    const second: string[] = []
    const a = openStream((t) => first.push(t))
    const b = openStream((t) => second.push(t))
    await flushMicrotasks()
    expect(b.mode).toBe('shared')
    expect(FakeEventSource.instances).toHaveLength(1)
    expect(fakes.locks.pending(STREAM_NAME)).toBe(2)
    FakeEventSource.instances[0].emit('results.changed')
    await flushMicrotasks()
    expect(first).toEqual(['results.changed'])
    expect(second).toEqual(['results.changed'])
    a.close()
    b.close()
  })

  it('the holder still posts an event when its own handler throws', async () => {
    const second: string[] = []
    const a = openStream(() => {
      throw new Error('handler failed')
    })
    const b = openStream((t) => second.push(t))
    await flushMicrotasks()
    expect(() => FakeEventSource.instances[0].emit('verdict.changed')).toThrow('handler failed')
    await flushMicrotasks()
    expect(second).toEqual(['verdict.changed'])
    a.close()
    b.close()
  })

  it('ignores a channel message that is not a known type', async () => {
    const seen: string[] = []
    const stream = openStream((t) => seen.push(t))
    await flushMicrotasks()
    const other = new FakeBroadcastChannel(STREAM_NAME)
    other.postMessage('verdict.changed')
    other.postMessage('something.else')
    other.postMessage({ type: 'verdict.changed' })
    other.postMessage(7)
    await flushMicrotasks()
    expect(seen).toEqual(['verdict.changed'])
    stream.close()
  })

  it('falls back to polling when Web Locks or BroadcastChannel is missing, and opens no stream', async () => {
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    const neither = openStream(() => {})
    expect(neither.mode).toBe('polling')

    // Only one of the two missing is enough to fall back.
    uninstallStreamFakes()
    fakes = installStreamFakes()
    vi.stubGlobal('BroadcastChannel', undefined)
    const noChannel = openStream(() => {})
    expect(noChannel.mode).toBe('polling')

    uninstallStreamFakes()
    installStreamFakes()
    Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined })
    const noLocks = openStream(() => {})
    expect(noLocks.mode).toBe('polling')

    await flushMicrotasks()
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(FakeBroadcastChannel.instances).toHaveLength(0)
    neither.close()
    noChannel.close()
    noLocks.close()
  })

  it('close() releases the lock it holds and closes its EventSource', async () => {
    const a = openStream(() => {})
    await flushMicrotasks()
    a.close()
    await flushMicrotasks()
    expect(FakeEventSource.open()).toHaveLength(0)
    expect(fakes.locks.isHeld(STREAM_NAME)).toBe(false)
  })

  it('close() before the grant leaves no EventSource and no lock behind', async () => {
    const a = openStream(() => {})
    a.close()
    const b = openStream(() => {})
    await flushMicrotasks()
    expect(FakeEventSource.instances).toHaveLength(1)
    expect(fakes.locks.pending(STREAM_NAME)).toBe(1)
    b.close()
    await flushMicrotasks()
    expect(fakes.locks.pending(STREAM_NAME)).toBe(0)
  })

  describe('a source that ends for good', () => {
    beforeEach(() => vi.useFakeTimers())
    afterEach(() => vi.useRealTimers())

    it('a CLOSED source is replaced after 10 s and at most one source is open at any time', async () => {
      const seen: string[] = []
      const stream = openStream((t) => seen.push(t))
      await flushMicrotasks()
      const first = FakeEventSource.instances[0]
      first.fail(true)
      expect(FakeEventSource.open()).toHaveLength(0)
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS - 1)
      expect(FakeEventSource.instances).toHaveLength(1)
      await vi.advanceTimersByTimeAsync(1)
      expect(FakeEventSource.instances).toHaveLength(2)
      expect(FakeEventSource.open()).toHaveLength(1)

      // It keeps trying every 10 s until a source opens, and keeps the lock.
      FakeEventSource.instances[1].fail(true)
      FakeEventSource.instances[1].fail(true)        // a repeated error schedules once
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS)
      expect(FakeEventSource.instances).toHaveLength(3)
      expect(FakeEventSource.open()).toHaveLength(1)
      expect(fakes.locks.isHeld(STREAM_NAME)).toBe(true)
      expect(fakes.locks.pending(STREAM_NAME)).toBe(1)

      FakeEventSource.instances[2].emit('hello')
      expect(seen).toEqual(['hello'])
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3)
      expect(FakeEventSource.instances).toHaveLength(3)
      stream.close()
    })

    it('an EventSource that cannot be created is tried again after 10 s, with the lock kept', async () => {
      FakeEventSource.throwOnConstruct = 2
      const stream = openStream(() => {})
      await flushMicrotasks()
      expect(FakeEventSource.instances).toHaveLength(0)
      expect(fakes.locks.isHeld(STREAM_NAME)).toBe(true)
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS)
      expect(FakeEventSource.instances).toHaveLength(0)
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS)
      expect(FakeEventSource.open()).toHaveLength(1)
      expect(fakes.locks.pending(STREAM_NAME)).toBe(1)
      stream.close()
    })

    it('a CONNECTING source is not replaced', async () => {
      const stream = openStream(() => {})
      await flushMicrotasks()
      FakeEventSource.instances[0].emit('hello')
      FakeEventSource.instances[0].fail(false)       // the browser is retrying
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3)
      expect(FakeEventSource.instances).toHaveLength(1)
      expect(FakeEventSource.instances[0].readyState).toBe(FakeEventSource.CONNECTING)
      stream.close()
    })

    it('close() during the wait opens nothing afterwards', async () => {
      const stream = openStream(() => {})
      await flushMicrotasks()
      FakeEventSource.instances[0].fail(true)
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS / 2)
      stream.close()
      expect(vi.getTimerCount()).toBe(0)            // the reopen is cancelled, not merely ignored
      await vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3)
      await flushMicrotasks()
      expect(FakeEventSource.instances).toHaveLength(1)
      expect(fakes.locks.isHeld(STREAM_NAME)).toBe(false)
    })
  })
})

describe('INVALIDATES', () => {
  const marks = (type: keyof typeof INVALIDATES, key: readonly unknown[]) => {
    const mapped = INVALIDATES[type]
    return mapped === 'all' || mapped.some((k) => JSON.stringify(k) === JSON.stringify(key))
  }

  it('results.changed and config.changed mark every Dashboard query stale', () => {
    for (const type of ['results.changed', 'config.changed'] as const) {
      for (const key of [keys.dashboardAll, keys.sampleTable, keys.notices]) {
        expect(marks(type, key), `${type} ${JSON.stringify(key)}`).toBe(true)
      }
    }
  })

  it('the Dashboard tiles and the general alerts follow the run status, the table follows the sample list', () => {
    // The waiting banner and the backlog, completion and error notices change with the run.
    expect(marks('run.status', keys.dashboardAll)).toBe(true)
    expect(marks('run.status', keys.notices)).toBe(true)
    expect(marks('run.status', keys.sampleTable)).toBe(false)
    for (const key of [keys.dashboardAll, keys.sampleTable, keys.notices]) expect(marks('samples.changed', key)).toBe(true)
  })

  it('an open report follows the results, the configuration, the sample list and the verdict', () => {
    for (const type of ['results.changed', 'config.changed', 'samples.changed', 'verdict.changed'] as const) {
      expect(marks(type, keys.reportAll), type).toBe(true)
    }
    expect(marks('run.status', keys.reportAll)).toBe(false)
    const prefix = JSON.stringify(keys.reportAll).slice(0, -1)
    expect(JSON.stringify(keys.report('alert', 263, undefined)).startsWith(prefix)).toBe(true)
    expect(JSON.stringify(keys.report('watched', 1, 'all')).startsWith(prefix)).toBe(true)
    expect(keys.report('watched', 1, 'all')).not.toEqual(keys.report('watched', 1, undefined))
    expect(keys.report('alert', 1, undefined)).not.toEqual(keys.report('organism', 1, undefined))
  })

  it('the Reports page follows the results, the configuration and the run status', () => {
    // MultiQC and the Nextflow reports are written at the run's end, in folders the
    // results fingerprint does not watch; the end arrives as a run.status.
    for (const type of ['results.changed', 'config.changed', 'run.status'] as const) expect(marks(type, keys.reports), type).toBe(true)
    expect(keys.reports).not.toEqual(keys.reportAll)
    // The pathogen report's prefix does not cover the Reports page, nor the other way round.
    expect(JSON.stringify(keys.reports).startsWith(JSON.stringify(keys.reportAll).slice(0, -1) + ',')).toBe(false)
  })

  it('the QC page: results and configuration mark every QC query stale, the run status and the sample list the view', () => {
    for (const type of ['results.changed', 'config.changed'] as const) expect(marks(type, keys.qcAll), type).toBe(true)
    for (const type of ['run.status', 'samples.changed'] as const) {
      expect(marks(type, keys.qcViewAll), type).toBe(true)
      expect(marks(type, keys.qcAll), type).toBe(false)
    }
    const all = JSON.stringify(keys.qcAll).slice(0, -1)
    const view = JSON.stringify(keys.qcViewAll).slice(0, -1)
    for (const key of [keys.qc(undefined), keys.qc('table'), keys.qcTable, keys.qcCharts]) {
      expect(JSON.stringify(key).startsWith(all + ','), JSON.stringify(key)).toBe(true)
    }
    expect(JSON.stringify(keys.qc(undefined)).startsWith(view + ',')).toBe(true)
    expect(JSON.stringify(keys.qc('table')).startsWith(view + ',')).toBe(true)
    // The table and the charts are not views: the run status does not refetch them.
    for (const key of [keys.qcTable, keys.qcCharts]) expect(JSON.stringify(key).startsWith(view + ',')).toBe(false)
    expect(keys.qc('all')).not.toEqual(keys.qc(undefined))
  })

  it('the Validation page follows the results, the configuration, the sample list and the run status', () => {
    for (const type of ['results.changed', 'config.changed', 'samples.changed', 'run.status'] as const) {
      expect(marks(type, keys.validationAll), type).toBe(true)
    }
    expect(marks('verdict.changed', keys.validationAll)).toBe(false)
    // Each sample's alerts follow the verdict's.
    expect(marks('verdict.changed', keys.samples)).toBe(true)
    expect(marks('verdict.changed', keys.sampleTable)).toBe(true)
    const prefix = JSON.stringify(keys.validationAll).slice(0, -1)
    for (const key of [keys.validation(undefined, ''), keys.validation('all', '?view=batch')]) {
      expect(JSON.stringify(key).startsWith(prefix + ','), JSON.stringify(key)).toBe(true)
    }
    expect(keys.validation('all', '')).not.toEqual(keys.validation(undefined, ''))
    expect(keys.validation(undefined, '')).not.toEqual(keys.validation(undefined, '?view=batch'))
  })

  it('a job event marks every job query stale, and job.done the run status too', () => {
    // Events carry no payload a client reads: the page refetches the job it follows.
    for (const type of ['job.progress', 'job.done'] as const) {
      expect(marks(type, keys.jobsAll), type).toBe(true)
      const prefix = JSON.stringify(keys.jobsAll).slice(0, -1)
      for (const key of [keys.jobs, keys.job('abc')]) {
        expect(JSON.stringify(key).startsWith(prefix + ','), JSON.stringify(key)).toBe(true)
      }
    }
    expect(marks('job.done', keys.runStatus)).toBe(true)
    expect(marks('job.progress', keys.runStatus)).toBe(false)
    expect(keys.job('list')).not.toEqual(keys.jobs)
    // No other event refetches a job: a job changes only through its own events.
    for (const type of ['run.status', 'results.changed', 'config.changed', 'samples.changed',
      'verdict.changed', 'readiness.changed', 'heartbeat', 'alerts.acknowledged'] as const) {
      expect(marks(type, keys.jobsAll), type).toBe(false)
    }
  })

  it('what can change whether a validation is possible marks the offer stale', () => {
    for (const type of ['run.status', 'job.done', 'config.changed'] as const) {
      expect(marks(type, keys.validationOffer), type).toBe(true)
    }
    // Its own prefix: the results of every page do not read it again, nor a finished validation's answer.
    for (const type of ['results.changed', 'job.progress', 'heartbeat'] as const) {
      expect(marks(type, keys.validationOffer), type).toBe(false)
    }
    for (const type of EVENT_TYPES.filter((t) => INVALIDATES[t] !== 'all')) {
      expect(marks(type, keys.validationOutcome('v1')), type).toBe(false)
    }
  })

  it('config.changed marks the Preparation page and the Watchlist page stale; job.done leaves them to the kind check', () => {
    // The configuration names the database and the watchlist which genomes
    // count. A job's end changes them only for some kinds (a preparation, a
    // genome job, a watchlist import or verification), and job.done carries
    // no kind: the connection asks GET /jobs which job ended (jobEnds.ts).
    expect(marks('config.changed', keys.preparationAll)).toBe(true)
    expect(marks('config.changed', keys.watchlistAll)).toBe(true)
    expect(marks('job.done', keys.preparationAll)).toBe(false)
    expect(marks('job.done', keys.watchlistAll)).toBe(false)
    const prefix = JSON.stringify(keys.preparationAll).slice(0, -1)
    expect(JSON.stringify(keys.preparation('?show=present')).startsWith(prefix + ',')).toBe(true)
    expect(JSON.stringify(keys.preparationUnrecognised).startsWith(prefix + ',')).toBe(true)
    // Progress changes no record, and the run status no preparation.
    for (const type of ['job.progress', 'run.status', 'results.changed'] as const) {
      expect(marks(type, keys.preparationAll), type).toBe(false)
    }
  })

  it('the run status and the configuration mark the Deployment page stale; job.done leaves it to the kind check', () => {
    // The page states an analysis that runs (an import is refused, an export
    // competes with it) and offline mode.
    for (const type of ['run.status', 'config.changed'] as const) {
      expect(marks(type, keys.deploymentAll), type).toBe(true)
    }
    expect(marks('job.done', keys.deploymentAll)).toBe(false)
    expect(JSON.stringify(keys.deployment).startsWith(JSON.stringify(keys.deploymentAll).slice(0, -1) + ',')).toBe(true)
    // An ended job's details do not change: no event's prefix covers them,
    // job.progress and job.done of any job included (a resync reads all).
    const detail = JSON.stringify(keys.deploymentJob('j1'))
    for (const [type, mapped] of Object.entries(INVALIDATES)) {
      if (mapped === 'all') continue
      for (const key of mapped) {
        const prefix = JSON.stringify(key).slice(0, -1)
        expect(detail === JSON.stringify(key) || detail.startsWith(prefix + ','), `${type} ${JSON.stringify(key)}`).toBe(false)
      }
    }
  })

  it('alerts.acknowledged marks exactly the queries that state an acknowledgement stale', () => {
    expect(INVALIDATES['alerts.acknowledged']).toEqual([keys.verdict, keys.alerts, keys.reportAll])
  })

  it('readiness.changed and config.changed mark the run status stale: its controls follow both', () => {
    // Whether Start is available depends on the readiness result for the
    // session's configuration (/run/status controls).
    for (const type of ['readiness.changed', 'config.changed'] as const) {
      expect(marks(type, keys.runStatus), type).toBe(true)
    }
    expect(marks('readiness.changed', keys.readiness)).toBe(true)
  })

  it('one prefix covers the tiles of All Samples and of every sample, apart from the table', () => {
    const prefix = JSON.stringify(keys.dashboardAll).slice(0, -1)
    expect(JSON.stringify(keys.dashboard(undefined)).startsWith(prefix)).toBe(true)
    expect(JSON.stringify(keys.dashboard('table')).startsWith(prefix)).toBe(true)
    expect(keys.dashboard('table')).not.toEqual(keys.sampleTable)
    expect(keys.dashboard('all')).not.toEqual(keys.dashboard(undefined))
  })
})
