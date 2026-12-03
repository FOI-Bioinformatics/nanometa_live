// The jobs the Watchlist page starts and follows (an import, a verification,
// a lookup): the request that starts one, the job's record while it runs and
// once it ended, and Cancel. Every sentence is the server's.

import { useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'

import {
  api, ApiError, type JobCancelRefusal, type JobView, type WatchlistJobAnswer, type WatchlistJobRefusal,
  type WatchlistJobStarted,
} from '../api/client'
import { isGone, keys, useJob } from '../api/queries'
import { failureOf, type WatchlistNotice } from './outcome'

export interface WatchlistJob {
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
  start: (request: () => Promise<WatchlistJobAnswer>) => Promise<WatchlistJobAnswer | null>
  /** Ask the server to stop the job followed. */
  cancel: () => Promise<void>
  /** Close the request's notice. */
  dismiss: () => void
  /** Let the job followed go (its outcome was read). */
  clear: () => void
}

/**
 * One job of the page. While a request is in flight, or the job runs, its
 * start button waits. When the job ends and `refreshOnEnd` is set, the page
 * is read again: the change moved the watchlist's version, and the event
 * that says so may come before or after the job's own.
 */
export function useWatchlistJob(refreshOnEnd = true): WatchlistJob {
  const client = useQueryClient()
  const [jobId, setJobId] = useState<string | null>(null)
  const [pending, setPending] = useState<'start' | 'cancel' | null>(null)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)
  const job = useJob(jobId)
  const ended = jobId !== null && (isGone(job.error) || (job.data !== undefined && job.data.ended_at !== null))
  const running = jobId !== null && !ended

  const refreshed = useRef<string | null>(null)
  useEffect(() => {
    if (!ended || !refreshOnEnd || jobId === null || refreshed.current === jobId) return
    refreshed.current = jobId
    void client.invalidateQueries({ queryKey: keys.watchlistAll })
  }, [ended, refreshOnEnd, jobId, client])

  const start = useCallback(async (request: () => Promise<WatchlistJobAnswer>) => {
    setPending('start')
    setNotice(null)
    try {
      const answer = await request()
      if (answer.status === 409) {
        const refusal = answer.body as WatchlistJobRefusal
        setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
        return answer
      }
      const started = (answer.body as WatchlistJobStarted).job
      client.setQueryData(keys.job(started.id), started)
      // Its events may have come before this answer was handled; they found
      // no query to mark, so the record is read once more.
      void client.invalidateQueries({ queryKey: keys.job(started.id) })
      setJobId(started.id)
      return answer
    } catch (error) {
      setNotice(failureOf(error))
      return null
    } finally {
      setPending(null)
    }
  }, [client])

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
  }
}

/** The server's sentence of a failed read (a 404 of a job no longer kept), else `fallback`. */
export function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.detail !== null ? error.detail : fallback
}
