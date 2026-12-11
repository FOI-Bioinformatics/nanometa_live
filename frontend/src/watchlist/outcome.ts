// What a write of the Watchlist page came back with, as the notice to show.

import { ApiError, type WatchlistChanged, type WatchlistRefusal, type WatchlistWriteAnswer } from '../api/client'

/**
 * The answer of the last request: a change (polite), and a refusal, a 403
 * or a request without an answer (assertive).
 */
export type WatchlistNotice =
  /** `unchanged`: the watchlist held what was asked for already (the sentence says so). */
  | { kind: 'changed'; sentence: string; unchanged?: boolean }
  | { kind: 'refusal'; title: string; detail: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }
  /** A Cancel the server refused (the job had ended, or cannot be cancelled): its sentence. */
  | { kind: 'cancelRefused'; detail: string }

/** The notice of a write's answer: 200 a change, 409 a refusal. */
export function noticeOf(answer: WatchlistWriteAnswer): WatchlistNotice {
  if (answer.status === 409) {
    const refusal = answer.body as WatchlistRefusal
    return { kind: 'refusal', title: refusal.title, detail: refusal.detail }
  }
  const { sentence, changed } = answer.body as WatchlistChanged
  return { kind: 'changed', sentence, unchanged: !changed }
}

/** The notice of a request that threw: the guard's sentence (403, with Reload when it can help), or the page's own words. */
export function failureOf(error: unknown): WatchlistNotice {
  if (error instanceof ApiError && error.status === 403) return { kind: 'denied', sentence: error.detail, reload: error.reload }
  return { kind: 'failed' }
}
