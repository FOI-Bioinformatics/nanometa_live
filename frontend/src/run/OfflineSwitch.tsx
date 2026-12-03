import { ActionIcon, Button, VisuallyHidden } from '@mantine/core'
import { IconInfoCircle, IconX } from '@tabler/icons-react'
import { useId } from 'react'

import { useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { runLevelStyle } from '../theme/tone'
import { page } from './context'
import { useOffline, type OfflineNotice } from './offline'
import { OWN_WORDS, WORDS } from './words'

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
    <div className="nm-run-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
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
 * (ruling 8). The mode shown is the server's (/run/status `offline`). While
 * the switch this page sent is unanswered, or the run status is not
 * current, the switch waits. The OFFLINE badge follows the same mode. Its
 * answer is shown by OfflineNotices.
 */
export function OfflineSwitch() {
  const query = useRunStatus()
  const offlineActions = useOffline()
  const helpId = useId()
  const staleId = useId()
  const badge = runLevelStyle('warning')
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
                  disabled={offlineActions.pending || notCurrent}
                  title={WORDS.offlineTitle}
                  aria-describedby={notCurrent ? `${helpId} ${staleId}` : helpId}
                  onChange={(e) => offlineActions.change(e.currentTarget.checked)}
                />
                {WORDS.offlineLabel}
              </label>
              <span className="nm-offline-tip" title={WORDS.offlineHelp}>
                <IconInfoCircle size={14} aria-hidden="true" />
              </span>
              <VisuallyHidden id={helpId}>{WORDS.offlineHelp}</VisuallyHidden>
              {notCurrent && <VisuallyHidden id={staleId}>{OWN_WORDS.offlineStale}</VisuallyHidden>}
              {offline && (
                <span className="nm-offline-badge" style={{ background: badge.bg, borderColor: badge.border, color: badge.fg }}>
                  {WORDS.offlineBadge}
                </span>
              )}
            </span>
          )
        }}
      </QueryFrame>
    </div>
  )
}

/**
 * The offline switch's answer, in the banner's flow below the run details,
 * beside the run control's notices: two live regions, polite for Python's
 * notice and assertive for a refusal, a 403 or a failed request. In the
 * flow, never placed over the verdict strip or a dialog.
 */
export function OfflineNotices() {
  const { notice, dismiss } = useOffline()
  const box = notice === null ? null : <NoticeBox notice={notice} onDismiss={dismiss} />
  return (
    <div className="nm-run-notices">
      <div role="status" aria-live="polite" aria-label={OWN_WORDS.offlineNotices}>{notice?.kind === 'notice' ? box : null}</div>
      <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.offlineNotices}>{notice !== null && notice.kind !== 'notice' ? box : null}</div>
    </div>
  )
}
