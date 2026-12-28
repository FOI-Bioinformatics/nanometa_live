// The box that draws a notice of the Configuration page or one of its
// dialogs, and the two live regions that hold one. Every sentence is the
// server's, except the page's own words for a request that got no answer.

import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import type { PageNotice } from './outcome'
import { OWN_WORDS } from './words'

export function NoticeBox({ level, title, text, lines, onDismiss, children }: {
  level: string; title?: string; text: string | null; lines?: string[]; onDismiss: () => void; children?: ReactNode
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-config-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-config-sentence-icon" />
      <div className="nm-config-notice-body">
        {title !== undefined && <strong>{title}</strong>}
        {text !== null && <span className="nm-config-message">{text}</span>}
        {lines !== undefined && lines.length > 0 && <ul className="nm-config-notice-lines">{lines.map((l) => <li key={l}>{l}</li>)}</ul>}
        {children}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.dismiss} onClick={onDismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

function noticeBox(notice: PageNotice, dismiss: () => void): ReactNode {
  switch (notice.kind) {
    case 'notice':
      return <NoticeBox level={notice.notice.level} title={notice.notice.title} text={notice.notice.message} onDismiss={dismiss} />
    case 'refusal':
      return (
        <NoticeBox level={notice.refusal.level} title={notice.refusal.title} text={notice.refusal.message}
          lines={notice.lines} onDismiss={dismiss} />
      )
    case 'stale':
    case 'sentence':
      return <NoticeBox level="warning" text={notice.message} onDismiss={dismiss} />
    case 'denied':
      return (
        <NoticeBox level="danger" text={notice.sentence ?? RUN_WORDS.deniedFallback} onDismiss={dismiss}>
          {notice.reload && <Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button>}
        </NoticeBox>
      )
    case 'failed':
      return <NoticeBox level="danger" text={OWN_WORDS.requestFailed} onDismiss={dismiss} />
  }
}

/** The two live regions of one notice: polite for an accepted change, assertive for the rest. */
export function NoticeRegions({ notice, label, onDismiss }: {
  notice: PageNotice | null; label: string; onDismiss: () => void
}) {
  const polite = notice?.kind === 'notice' ? noticeBox(notice, onDismiss) : null
  const assertive = notice !== null && notice.kind !== 'notice' ? noticeBox(notice, onDismiss) : null
  return (
    <div className="nm-config-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}

