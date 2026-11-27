import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { useConnection } from '../api/connection'
import { StateFrame } from './StateFrame'

export interface QueryFrameProps<T> {
  query: UseQueryResult<T>
  /** Shown, with Retry, when the first request failed and there is no data. */
  errorText: string
  /** Shown beside the last data while it is not being kept current. */
  staleText: string
  /** With isEmpty: what an answer that holds nothing means. */
  emptyText?: string
  isEmpty?: (data: T) => boolean
  inline?: boolean
  /** False where another frame of the same query offers the Retry. */
  retry?: boolean
  children: (data: T) => ReactNode
}

/**
 * The four states of a component that shows one query: a skeleton until the
 * first answer (never a spinner over old data), the data, the last data with
 * the stale text while the connection is lost or after a refetch failed, and
 * the error text with Retry when there is no data at all.
 */
export function QueryFrame<T>(props: QueryFrameProps<T>) {
  const connection = useConnection()
  const { query, inline } = props
  const data = query.data
  if (data === undefined) {
    if (query.isError) {
      return (
        <StateFrame
          state="error"
          inline={inline}
          errorText={props.errorText}
          onRetry={props.retry === false ? undefined : () => void query.refetch()}
        >
          {null}
        </StateFrame>
      )
    }
    return <StateFrame state="loading" inline={inline}>{null}</StateFrame>
  }
  const empty = props.isEmpty?.(data) === true && props.emptyText !== undefined
  const stale = connection === 'lost' || query.isError
  if (empty && !stale) {
    return <StateFrame state="empty" inline={inline} emptyText={props.emptyText as string}>{null}</StateFrame>
  }
  const content = empty ? props.emptyText : props.children(data)
  if (stale) {
    return <StateFrame state="stale" inline={inline} staleText={props.staleText}>{content}</StateFrame>
  }
  return <StateFrame state="ready" inline={inline}>{content}</StateFrame>
}
