import { ActionIcon, Button, VisuallyHidden } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { IconInfoCircle, IconX } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { api, ApiError, type ConfigNoticeView, type RunStatusResponse } from '../api/client'
import { keys, useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { runLevelStyle } from '../theme/tone'
import { page } from './context'
import { OWN_WORDS, WORDS } from './words'

/** What the last switch this page sent came back with; every sentence is the server's but the failed request's. */
type OfflineNotice =
  | { kind: 'notice'; notice: ConfigNoticeView }
  | { kind: 'refused'; title: string; message: string; level: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

function NoticeBox({ notice, onDismiss }: { notice: OfflineNotice; onDismiss: () => void }) {
  let level = 'danger'
  let title: string | undefined
  let text: string = OWN_WORDS.offlineFailed
  if (notice.kind === 'notice' || notice.kind === 'refused') {
    const n = notice.kind === 'notice' ? notice.notice : notice
    level = n.level
    title = n.title
    text = n.message
  } else if (notice.kind === 'denied') {
    text = notice.sentence ?? OWN_WORDS.deniedFallback
  }
  const style = runLevelStyle(level)
  return (
    <div className="nm-run-notice nm-offline-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-run-notice-icon" />
      <div className="nm-run-notice-body">
        {title !== undefined && <strong>{title}</strong>}
        <span className="nm-run-message">{text}</span>
        {notice.kind === 'denied' && notice.reload && (
          <Button size="xs" variant="default" onClick={() => page.reload()}>{OWN_WORDS.reload}</Button>
        )}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.dismiss} onClick={onDismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

/**
 * The offline switch in the header, beside the run control, as Dash's
 * (ruling 8). The mode shown is the server's (/run/status `offline`); a
 * switch sends PUT /config/offline, which Python applies once for the
 * process and keeps for the next session, and its notice is shown below the
 * switch. While the request is unanswered, or the run status is not
 * current, the switch waits. The OFFLINE badge follows the same mode.
 */
export function OfflineSwitch() {
  const client = useQueryClient()
  const query = useRunStatus()
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<OfflineNotice | null>(null)
  const helpId = useId()
  const staleId = useId()

  const change = async (offline: boolean) => {
    setPending(true)
    setNotice(null)
    try {
      const { status, body } = await api.configOffline(offline)
      if (status !== 409 && body.view) {
        const held = body.view.offline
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
  }

  const box = notice === null ? null : <NoticeBox notice={notice} onDismiss={() => setNotice(null)} />
  return (
    <div className="nm-offline">
      <QueryFrame query={query} inline retry={false} marksStale errorText={OWN_WORDS.offlineStale}>
        {({ offline }, stale) => {
          const notCurrent = stale !== null
          return (
            <span className="nm-offline-control" title={WORDS.offlineTitle}>
              <label className="nm-offline-label">
                <input
                  type="checkbox"
                  role="switch"
                  className="nm-offline-switch"
                  checked={offline}
                  disabled={pending || notCurrent}
                  title={WORDS.offlineTitle}
                  aria-describedby={notCurrent ? `${helpId} ${staleId}` : helpId}
                  onChange={(e) => void change(e.currentTarget.checked)}
                />
                {WORDS.offlineLabel}
              </label>
              <span className="nm-offline-tip" title={WORDS.offlineHelp}>
                <IconInfoCircle size={14} aria-hidden="true" />
              </span>
              <VisuallyHidden id={helpId}>{WORDS.offlineHelp}</VisuallyHidden>
              {notCurrent && <VisuallyHidden id={staleId}>{OWN_WORDS.offlineStale}</VisuallyHidden>}
              {offline && (
                <span className="nm-offline-badge" style={(() => {
                  const s = runLevelStyle('warning')
                  return { background: s.bg, borderColor: s.border, color: s.fg }
                })()}>
                  {WORDS.offlineBadge}
                </span>
              )}
            </span>
          )
        }}
      </QueryFrame>
      <div className="nm-offline-notices">
        <div role="status" aria-live="polite" aria-label={OWN_WORDS.offlineNotices}>{notice?.kind === 'notice' ? box : null}</div>
        <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.offlineNotices}>{notice !== null && notice.kind !== 'notice' ? box : null}</div>
      </div>
    </div>
  )
}
