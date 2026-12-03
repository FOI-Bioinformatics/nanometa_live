// The offline switch's shared state: the switch sits in the top bar and its
// notices in the banner's flow below the run details (as the run control's
// NoticeRegion), so both read one provider (OfflineProvider). Kept apart
// from the provider so that the provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { ConfigNoticeView } from '../api/client'

/** What the last switch this page sent came back with; every sentence is the server's but the failed request's. */
export type OfflineNotice =
  | { kind: 'notice'; notice: ConfigNoticeView }
  | { kind: 'refused'; title: string; message: string; level: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

export interface OfflineActions {
  /** True while the switch this page sent is unanswered. */
  pending: boolean
  notice: OfflineNotice | null
  change(offline: boolean): void
  dismiss(): void
}

export const OfflineContext = createContext<OfflineActions | null>(null)

export function useOffline(): OfflineActions {
  const value = useContext(OfflineContext)
  if (value === null) throw new Error('useOffline needs an OfflineProvider')
  return value
}
