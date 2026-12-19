// The jobs the Watchlist page starts and follows (an import, a verification,
// a lookup): the request that starts one, the job's record while it runs and
// once it ended, and Cancel. Every sentence is the server's. The follow
// itself (useFollowedJob) is not the Watchlist's alone: the Preparation page
// follows its jobs with it too.

import { useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  api, ApiError, type JobCancelRefusal, type JobView, type WatchlistJobAnswer, type WriteAnswer,
} from '../api/client'
import { PAGE_JOB_KINDS, type PageJobKind } from '../api/jobKinds'
import { isGone, keys, useJob, useJobs } from '../api/queries'
import { failureOf, type WatchlistNotice } from './outcome'

/**
 * The answer of a route that starts a job: 202 with the job, or 409 with the
 * refusal that says why none was started (its title and sentence).
 */
export type JobStartAnswer = WriteAnswer<{ job: JobView } | { title: string; detail: string }>

/** One job a page follows, started by a request answered with `A`. */
export interface FollowedJob<A extends JobStartAnswer = JobStartAnswer> {
  /** The job followed (null: none). */
  jobId: string | null
  job: UseQueryResult<JobView>
  /** The job followed has not ended. */
  running: boolean
  /** The job followed has ended, or the server no longer keeps it. */
  ended: boolean
  /** The request in flight: its button waits until it is answered. */
  pending: 'start' | 'cancel' | null
  /** The answer of the last request when it is not a job: a refusal, a 403, no answer. */
  notice: WatchlistNotice | null
  /** Send `request`; a 202 is followed. Returns the answer (null when none came). */
  start: (request: () => Promise<A>) => Promise<A | null>
  /** Ask the server to stop the job followed. */
  cancel: () => Promise<void>
  /** Close the request's notice. */
  dismiss: () => void
  /** Let the job followed go (its outcome was read). */
  clear: () => void
  /** Follow a job this page did not start (a reload, another tab). */
  adopt: (job: JobView) => void
}

/** A job of the Watchlist page. */
export type WatchlistJob = FollowedJob<WatchlistJobAnswer>

/** What a job's follow shows, without its start (JobRegions). */
export type JobFollowView = Omit<FollowedJob, 'start'>

const WATCHLIST_REFRESH: readonly (readonly unknown[])[] = [keys.watchlistAll]
const NO_REFRESH: readonly (readonly unknown[])[] = []

/**
 * One job of the Watchlist page. When the job ends and `refreshOnEnd` is
 * set, the page is read again: the change moved the watchlist's version, and
 * the event that says so may come before or after the job's own.
 */
export function useWatchlistJob(refreshOnEnd = true): WatchlistJob {
  return useFollowedJob<WatchlistJobAnswer>(refreshOnEnd ? WATCHLIST_REFRESH : NO_REFRESH)
}

/**
 * One job of a page. While a request is in flight, or the job runs, its
 * start button waits. When the job ends, the queries under each prefix of
 * `refresh` are read again (a constant: it is compared by identity).
 */
export function useFollowedJob<A extends JobStartAnswer>(refresh: readonly (readonly unknown[])[]): FollowedJob<A> {
  const client = useQueryClient()
  const [jobId, setJobId] = useState<string | null>(null)
  const [pending, setPending] = useState<'start' | 'cancel' | null>(null)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)
  const job = useJob(jobId)
  const ended = jobId !== null && (isGone(job.error) || (job.data !== undefined && job.data.ended_at !== null))
  const running = jobId !== null && !ended

  const refreshed = useRef<string | null>(null)
  useEffect(() => {
    if (!ended || refresh.length === 0 || jobId === null || refreshed.current === jobId) return
    refreshed.current = jobId
    for (const queryKey of refresh) void client.invalidateQueries({ queryKey })
  }, [ended, refresh, jobId, client])

  const follow = useCallback((job: JobView) => {
    client.setQueryData(keys.job(job.id), job)
    // Its events may have come before this record was read; they found no
    // query to mark, so the record is read once more.
    void client.invalidateQueries({ queryKey: keys.job(job.id) })
    setJobId(job.id)
  }, [client])

  const start = useCallback(async (request: () => Promise<A>) => {
    setPending('start')
    setNotice(null)
    try {
      const answer = await request()
      if (answer.status === 409) {
        const refusal = answer.body as { title: string; detail: string }
        setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
        return answer
      }
      follow((answer.body as { job: JobView }).job)
      return answer
    } catch (error) {
      setNotice(failureOf(error))
      return null
    } finally {
      setPending(null)
    }
  }, [follow])

  const cancel = useCallback(async () => {
    if (jobId === null) return
    setPending('cancel')
    setNotice(null)
    try {
      const { status, body } = await api.jobCancel(jobId)
      if (status === 409) setNotice({ kind: 'cancelRefused', detail: (body as JobCancelRefusal).detail })
      else client.setQueryData(keys.job(jobId), body as JobView)
      // The cancel takes effect at the job's next step; its record is read again.
      void client.invalidateQueries({ queryKey: keys.job(jobId) })
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setPending(null)
    }
  }, [client, jobId])

  return {
    jobId, job, running, ended, pending, notice, start, cancel,
    dismiss: () => setNotice(null),
    clear: () => setJobId(null),
    adopt: (job: JobView) => {
      setNotice(null)
      follow(job)
    },
  }
}

/** The server's sentence of a failed read (a 404 of a job no longer kept), else `fallback`. */
export function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.detail !== null ? error.detail : fallback
}

/**
 * When a page opens, take up a job of each kind in `follows` (by the job
 * kind, one of PAGE_JOB_KINDS, the follow that takes it) that is queued or
 * running on the server
 * and that the page does not follow: one started before a reload, or from
 * another tab. Without it, the Watchlist page's Verify would be offered and
 * refused as busy, with no progress and no Cancel to point at. GET /jobs is
 * read once per opening of the page.
 */
export function useAdoptRunningJobs(follows: Partial<Record<PageJobKind, Pick<FollowedJob, 'running' | 'pending' | 'adopt'>>>) {
  const jobs = useJobs(true)
  const adopted = useRef(false)
  useEffect(() => {
    if (adopted.current || jobs.data === undefined) return
    adopted.current = true
    for (const kind of PAGE_JOB_KINDS) {
      const follow = follows[kind]
      if (follow === undefined || follow.running || follow.pending !== null) continue
      const found = jobs.data.jobs.find((j) => j.kind === kind && (j.state === 'queued' || j.state === 'running'))
      if (found !== undefined) follow.adopt(found)
    }
  }, [jobs.data, follows])
}
