import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import {
  api, ApiError, type CollisionView, type JobView, type RunStartResponse,
  type RunStatusResponse, type RunStopResponse, type WriteAnswer,
} from '../api/client'
import { useResyncCount } from '../api/connection'
import { keys, useRunStatus } from '../api/queries'
import { CollisionDialog } from './CollisionDialog'
import { RunContext, type Notice, type Pending, type RunActions } from './context'
import { StopDialog } from './StopDialog'

/**
 * The run control's state for the whole page: which dialog is open, which
 * request is in flight, which job is followed and the last notice. Nothing
 * here decides whether a start or a stop may happen, or what is said about
 * it: every answer is the server's (POST /run/start, POST /run/stop, GET
 * /jobs/{id}), and availability is /run/status `controls`.
 */
/** The controls a notice was shown under, compared as text. */
function controlsKey(status: RunStatusResponse | undefined): string {
  return JSON.stringify(status?.controls ?? null)
}

export function RunControlProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const runStatus = useRunStatus()
  const resyncs = useResyncCount()
  const [pending, setPending] = useState<Pending>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [shown, setShown] = useState<{ notice: Notice; controls: string; resyncs: number } | null>(null)
  const [collision, setCollision] = useState<CollisionView | null>(null)
  const [stopOpen, setStopOpen] = useState(false)

  // A request's notice describes the state it was given in. It is removed
  // once the run status's controls differ from those held then, or the
  // stream made the page read everything again: a refusal ("A start or stop
  // is already in progress.") must not stay under an enabled Start.
  // (State adjusted while rendering, React's pattern for a value that follows
  // another: an effect would draw the outdated notice once more first.)
  const currentControls = controlsKey(runStatus.data)
  if (shown !== null && (shown.controls !== currentControls || shown.resyncs !== resyncs)) {
    setShown(null)
  }
  const notice = shown?.notice ?? null
  // The count when an answer arrives, also for a request sent before a resync.
  const resyncsNow = useRef(resyncs)
  useEffect(() => {
    resyncsNow.current = resyncs
  }, [resyncs])
  const setNotice = useCallback((next: Notice | null) => {
    setShown(next === null ? null : {
      notice: next,
      controls: controlsKey(client.getQueryData<RunStatusResponse>(keys.runStatus)),
      resyncs: resyncsNow.current,
    })
  }, [client])

  // The Stop confirmation asks about a run the server lets stop; once it
  // does not (the run ended, or was stopped elsewhere), the dialog closes.
  // A stop this page sent closes it with its answer.
  const stopOffered = runStatus.data?.controls.stop.available === true
  if (stopOpen && !stopOffered && pending !== 'stop') setStopOpen(false)

  /** Follow a job the server began: hold its first record and read it again on its events. */
  const follow = useCallback(async (job: JobView | null) => {
    setNotice(null)
    if (job !== null) {
      client.setQueryData(keys.job(job.id), job)
      // Its events may have come before this answer was handled; they found
      // no query to mark, so the record is read once more.
      void client.invalidateQueries({ queryKey: keys.job(job.id) })
    }
    setJobId(job === null ? null : job.id)
    // The run state changes with the transition; read it before the button
    // is enabled again, so a second press meets the server's controls.
    await client.invalidateQueries({ queryKey: keys.runStatus })
  }, [client, setNotice])

  const fail = useCallback((error: unknown) => {
    setJobId(null)
    setNotice(error instanceof ApiError && error.status === 403
      ? { kind: 'denied', sentence: error.detail, reload: error.reload }
      : { kind: 'failed' })
  }, [setNotice])

  const send = useCallback(async (
    kind: Exclude<Pending, null>,
    request: () => Promise<WriteAnswer<RunStartResponse | RunStopResponse>>,
  ) => {
    setPending(kind)
    try {
      const { status, body } = await request()
      const answer = body as Partial<RunStartResponse>
      if (status !== 409) {
        setCollision(null)
        setStopOpen(false)
        await follow(answer.job ?? null)
      } else if (answer.collision) {
        setStopOpen(false)
        setCollision(answer.collision)
      } else if (answer.refusal) {
        setCollision(null)
        setStopOpen(false)
        setJobId(null)
        setNotice({ kind: 'refusal', refusal: answer.refusal })
      } else {
        throw new Error('a 409 answer without a collision or a refusal')
      }
    } catch (error) {
      setCollision(null)
      setStopOpen(false)
      fail(error)
    } finally {
      setPending(null)
    }
  }, [fail, follow, setNotice])

  const value = useMemo<RunActions>(() => ({
    pending, jobId, notice, collision, stopOpen,
    pressStart: () => void send('start', () => api.runStart()),
    decide: (decision) => {
      if (collision === null) return
      void send('decision', () => api.runStart({ decision, outdir: collision.outdir, key: collision.key }))
    },
    cancelCollision: () => {
      if (pending !== null) return
      setCollision(null)
      setJobId(null)
      setNotice({ kind: 'cancelled' })
    },
    openStop: () => setStopOpen(true),
    cancelStop: () => {
      if (pending === null) setStopOpen(false)
    },
    confirmStop: () => void send('stop', () => api.runStop()),
    dismiss: () => {
      setNotice(null)
      setJobId(null)
    },
  }), [pending, jobId, notice, collision, stopOpen, send, setNotice])

  return (
    <RunContext.Provider value={value}>
      {children}
      <StopDialog />
      <CollisionDialog />
    </RunContext.Provider>
  )
}
