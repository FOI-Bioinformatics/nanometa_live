// The run control's shared state: its type, the context that carries it
// (RunControlProvider fills it) and the page reload a 403 offers. Kept apart
// from the provider so that the provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { CollisionView, RefusalView, StartDecision } from '../api/client'

/**
 * What the notice region shows besides a job: the answer of the last request
 * this page sent. A refusal, a denial (403) and a failed request are
 * announced assertively; a cancelled collision politely. A notice describes
 * the state it was given in: it is removed when the run status's controls
 * change from those held then, or the stream makes the page read everything
 * again (hello, resync). A denial offers Reload when `reload` is true (the
 * server says a reload can help).
 */
export type Notice =
  | { kind: 'refusal'; refusal: RefusalView }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }
  | { kind: 'cancelled' }

/** Which request is in flight: its button is disabled until the answer. */
export type Pending = 'start' | 'decision' | 'stop' | null

export interface RunActions {
  pending: Pending
  /** The job this page started or stopped and follows; null when none. */
  jobId: string | null
  notice: Notice | null
  collision: CollisionView | null
  stopOpen: boolean
  pressStart(): void
  decide(decision: StartDecision): void
  cancelCollision(): void
  openStop(): void
  cancelStop(): void
  confirmStop(): void
  dismiss(): void
}

/** The page reload a 403 offers; a property so that a test can replace it. */
export const page = {
  reload(): void {
    window.location.reload()
  },
}

export const RunContext = createContext<RunActions | null>(null)

export function useRunActions(): RunActions {
  const value = useContext(RunContext)
  if (value === null) throw new Error('useRunActions needs a RunControlProvider')
  return value
}

