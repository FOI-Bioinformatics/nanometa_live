import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState, type ReactNode } from 'react'

import {
  api, ApiError, type CollisionView, type JobView, type RunStartResponse,
  type RunStopResponse, type WriteAnswer,
} from '../api/client'
import { keys } from '../api/queries'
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
export function RunControlProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const [pending, setPending] = useState<Pending>(null)
  const [jobId, setJobId] = useState<string | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [collision, setCollision] = useState<CollisionView | null>(null)
  const [stopOpen, setStopOpen] = useState(false)

  /** Follow a job the server began: hold its first record and read it again on its events. */
  const follow = useCallback(async (job: JobView | null) => {
    setNotice(null)
    if (job !== null) client.setQueryData(keys.job(job.id), job)
    setJobId(job === null ? null : job.id)
    // The run state changes with the transition; read it before the button
    // is enabled again, so a second press meets the server's controls.
    await client.invalidateQueries({ queryKey: keys.runStatus })
  }, [client])

  const fail = useCallback((error: unknown) => {
    setJobId(null)
    setNotice(error instanceof ApiError && error.status === 403
      ? { kind: 'denied', sentence: error.detail }
      : { kind: 'failed' })
  }, [])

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
  }, [fail, follow])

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
  }), [pending, jobId, notice, collision, stopOpen, send])

  return (
    <RunContext.Provider value={value}>
      {children}
      <StopDialog />
      <CollisionDialog />
    </RunContext.Provider>
  )
}
