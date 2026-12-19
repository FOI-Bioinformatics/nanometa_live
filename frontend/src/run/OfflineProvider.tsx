import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState, type ReactNode } from 'react'

import { api, ApiError, type RunStatusResponse } from '../api/client'
import { keys } from '../api/queries'
import { OfflineContext, type OfflineNotice } from './offline'

/**
 * The offline switch's state for the whole page: the request in flight and
 * its last answer. The mode itself is the server's (/run/status `offline`);
 * a switch sends PUT /config/offline, which Python applies once for the
 * process and keeps for the next session.
 */
export function OfflineProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<OfflineNotice | null>(null)

  const change = useCallback(async (offline: boolean) => {
    setPending(true)
    setNotice(null)
    try {
      const { status, body } = await api.configOffline(offline)
      if (status !== 409 && body.view) {
        const held = body.view.offline
        // A status read started before the answer would put the earlier mode back.
        await client.cancelQueries({ queryKey: keys.runStatus })
        client.setQueryData<RunStatusResponse>(keys.runStatus, (old) => (old ? { ...old, offline: held } : old))
        setNotice(body.notice ? { kind: 'notice', notice: body.notice } : null)
      } else if (body.refusal) {
        setNotice({ kind: 'refused', ...body.refusal })
      } else {
        throw new Error('an answer without a view or a refusal')
      }
    } catch (error) {
      setNotice(error instanceof ApiError && error.status === 403
        ? { kind: 'denied', sentence: error.detail, reload: error.reload }
        : { kind: 'failed' })
    } finally {
      setPending(false)
      void client.invalidateQueries({ queryKey: keys.runStatus })
      void client.invalidateQueries({ queryKey: keys.configAll })
    }
  }, [client])

  const value = useMemo(() => ({
    pending,
    notice,
    change: (offline: boolean) => void change(offline),
    dismiss: () => setNotice(null),
  }), [pending, notice, change])
  return <OfflineContext.Provider value={value}>{children}</OfflineContext.Provider>
}
