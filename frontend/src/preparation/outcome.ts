// What a write of the Preparation page came back with, as the notice to
// show (the Watchlist page's notice type: a change, a refusal, a 403, no
// answer, a refused Cancel), the time stamps the page shows and the id of a
// stage's item.

import type { PrepChanged, PreparationRefusal, PrepWriteAnswer } from '../api/client'
import type { WatchlistNotice } from '../watchlist/outcome'

export type PreparationNotice = WatchlistNotice
export { failureOf } from '../watchlist/outcome'

/** The notice of a write's answer: 200 or 202 a change, 409 a refusal. */
export function noticeOf(answer: PrepWriteAnswer): PreparationNotice {
  if (answer.status === 409) {
    const refusal = answer.body as PreparationRefusal
    return { kind: 'refusal', title: refusal.title, detail: refusal.detail }
  }
  return { kind: 'changed', sentence: (answer.body as PrepChanged).sentence }
}

const pad = (n: number) => String(n).padStart(2, '0')

/**
 * An ISO time stamp as Dash shows its last scan: YYYY-MM-DD HH:MM:SS in the
 * browser's local time; a text that is not a time is shown as sent.
 */
export function localStamp(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} `
    + `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

/** The id of a stage's item, which a readiness row's Fix link points at. */
export const stageAnchor = (stage: string) => `prep-stage-${stage}`
