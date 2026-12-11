// Acknowledging an alert: the request, what it came back with, and the
// context that carries both (AcknowledgeProvider fills it, in the shell).
// The buttons stand on the alert cards and in the Pathogen Report, and the
// answer is announced in one place, so they share one state. Kept apart from
// the provider so that the provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { AcknowledgeRequest } from '../api/client'

/** The last answer; every sentence is the server's but that of a request without an answer. */
export type AckNotice =
  | { kind: 'recorded'; sentence: string }
  | { kind: 'refused'; title: string; detail: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

export interface AcknowledgeActions {
  /** True from the press until the answer is in and what it changed was read again; every button waits. */
  pending: boolean
  notice: AckNotice | null
  /** True while a Pathogen Report is open: the notice is then drawn in that dialog, which hides the page. */
  inReport: boolean
  send(request: AcknowledgeRequest): void
  dismiss(): void
}

/**
 * Null outside the shell and in the catalogue (catalogue/fixed.tsx): no
 * Acknowledge button is drawn there, so that an example cannot write.
 */
export const AcknowledgeContext = createContext<AcknowledgeActions | null>(null)

export function useAcknowledge(): AcknowledgeActions | null {
  return useContext(AcknowledgeContext)
}
