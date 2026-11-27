import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { useConnection } from '../api/connection'
import { StateFrame, type Stale, type StaleMarkSize } from './StateFrame'

export interface QueryFrameProps<T> {
  query: UseQueryResult<T>
  /** Shown, with Retry, when the first request failed and there is no data. */
  errorText: string
  /** With isEmpty: what an answer that holds nothing means. */
  emptyText?: string
  isEmpty?: (data: T) => boolean
  inline?: boolean
  /** The stale mark's form (StateFrame); prominent unless set. */
  staleMark?: StaleMarkSize
  /** False where another frame of the same query offers the Retry. */
  retry?: boolean
  /**
   * True when the component places the stale mark itself (inside its own
   * box, as the verdict strip does): the frame then adds no mark and passes
   * `stale`, with the time the data was received, to children.
   */
  marksStale?: boolean
  children: (data: T, stale: Stale) => ReactNode
}

/**
 * The four states of a component that shows one query: a skeleton until the
 * first answer (never a spinner over old data), the data, the last data with
 * a "Not current" mark giving the time it was received while the connection
 * is lost or after a refetch failed, and
 * the error text with Retry when there is no data at all (Retry is disabled
 * and reads "Retrying" while a request is in flight).
 */
export function QueryFrame<T>(props: QueryFrameProps<T>) {
  const connection = useConnection()
  const { query, inline } = props
  const data = query.data
  if (data === undefined) {
    // A retry of a failed first request is pending, not loading: TanStack
    // clears the error while it runs, so the earlier failure is read from the
    // count of errors, and the error stays on screen with Retry disabled.
    if (query.isError || (query.isFetching && query.errorUpdateCount > 0)) {
      return (
        <StateFrame
          state="error"
          inline={inline}
          errorText={props.errorText}
          onRetry={props.retry === false ? undefined : () => void query.refetch()}
          retrying={query.isFetching}
        >
          {null}
        </StateFrame>
      )
    }
    return <StateFrame state="loading" inline={inline}>{null}</StateFrame>
  }
  const empty = props.isEmpty?.(data) === true && props.emptyText !== undefined
  const stale: Stale = connection === 'lost' || query.isError ? { receivedAt: query.dataUpdatedAt } : null
  if (empty && stale === null) {
    return <StateFrame state="empty" inline={inline} emptyText={props.emptyText as string}>{null}</StateFrame>
  }
  const content = empty ? props.emptyText : props.children(data, stale)
  if (stale !== null && !props.marksStale) {
    return (
      <StateFrame state="stale" inline={inline} receivedAt={stale.receivedAt} staleMark={props.staleMark}>
        {content}
      </StateFrame>
    )
  }
  return <StateFrame state="ready" inline={inline}>{content}</StateFrame>
}
