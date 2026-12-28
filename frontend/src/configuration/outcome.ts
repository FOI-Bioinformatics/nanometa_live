// What a request the Configuration page or one of its dialogs sent came
// back with, as the notice to show and the view to hold.

import {
  ApiError, type ConfigNoticeView, type ConfigRefusalView, type ConfigurationResponse,
  type ConfigurationViewModel, type WriteAnswer,
} from '../api/client'

/**
 * The answer of the last request: an accepted change's notice (polite), and
 * a refusal, the numbers refused before anything was sent, a stale answer,
 * the server's sentence for a name it does not list (404), a 403 or a
 * request without an answer (assertive).
 */
export type PageNotice =
  | { kind: 'notice'; notice: ConfigNoticeView }
  | { kind: 'refusal'; refusal: Pick<ConfigRefusalView, 'title' | 'message' | 'level'>; lines?: string[] }
  | { kind: 'stale'; message: string }
  | { kind: 'sentence'; message: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

/**
 * What a write's answer means for the page: the view it carries (an accepted
 * change, or the current view a stale answer carries), the sentences of a
 * refusal by field, and the notice to show.
 */
export interface Outcome {
  view: ConfigurationViewModel | null
  fields: Record<string, string>
  notice: PageNotice | null
}

export function outcomeOf({ status, body }: WriteAnswer<ConfigurationResponse>): Outcome {
  if (status !== 409 && body.view) {
    return { view: body.view, fields: {}, notice: body.notice ? { kind: 'notice', notice: body.notice } : null }
  }
  if (body.stale) return { view: body.stale.view, fields: {}, notice: { kind: 'stale', message: body.stale.message } }
  if (body.refusal) return { view: null, fields: body.refusal.fields, notice: { kind: 'refusal', refusal: body.refusal } }
  throw new Error('an answer without a view, a refusal or a stale view')
}

/**
 * The notice of a request that threw: the guard's sentence (403, with Reload
 * when it can help), the server's sentence for a name it does not list
 * (404), or the page's own words for a request without an answer.
 */
export function failureOf(error: unknown): PageNotice {
  if (error instanceof ApiError && error.status === 403) return { kind: 'denied', sentence: error.detail, reload: error.reload }
  if (error instanceof ApiError && error.status === 404 && error.detail !== null) return { kind: 'sentence', message: error.detail }
  return { kind: 'failed' }
}
