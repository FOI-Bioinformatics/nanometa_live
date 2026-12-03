// The box and the live regions that show the notice of a Watchlist write
// (outcome.ts). Every sentence is the server's, except the page's own words
// for a request that got no answer.

import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import type { WatchlistNotice } from './outcome'
import { OWN_WORDS } from './words'

function NoticeBox({ level, title, text, onDismiss, children }: {
  level: string; title?: string; text: string; onDismiss: () => void; children?: ReactNode
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-wl-box" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-wl-icon" />
      <div className="nm-wl-box-body">
        {title !== undefined && <strong>{title}</strong>}
        <span>{text}</span>
        {children}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.closeNotice} onClick={onDismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

function noticeBox(notice: WatchlistNotice, dismiss: () => void): ReactNode {
  switch (notice.kind) {
    case 'changed':
      return <NoticeBox level="success" text={notice.sentence} onDismiss={dismiss} />
    case 'refusal':
      return <NoticeBox level="warning" title={notice.title} text={notice.detail} onDismiss={dismiss} />
    case 'denied':
      return (
        <NoticeBox level="danger" text={notice.sentence ?? RUN_WORDS.deniedFallback} onDismiss={dismiss}>
          {notice.reload && (
            <div><Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button></div>
          )}
        </NoticeBox>
      )
    case 'failed':
      return <NoticeBox level="danger" text={OWN_WORDS.requestFailed} onDismiss={dismiss} />
  }
}

/** The two live regions of one notice: polite for a change, assertive for the rest. */
export function NoticeRegions({ notice, label, onDismiss }: {
  notice: WatchlistNotice | null; label: string; onDismiss: () => void
}) {
  const polite = notice?.kind === 'changed' ? noticeBox(notice, onDismiss) : null
  const assertive = notice !== null && notice.kind !== 'changed' ? noticeBox(notice, onDismiss) : null
  return (
    <div className="nm-wl-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}
