// The boxes and the live regions of the Deployment page. Every sentence is
// the server's, except the page's own words for a request that got no
// answer. A box carries its tone (data-tone): green is reserved for an
// earned ALL CLEAR, so a written bundle is plain, a bundle with warnings or
// an export waiting for a confirmation a caution.

import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import type { WatchlistNotice } from '../watchlist/outcome'
import { OWN_WORDS } from './words'

export function Box({ level, title, text, onDismiss, children }: {
  level: string; title?: string; text?: string; onDismiss?: () => void; children?: ReactNode
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-dep-box" data-tone={style.tone}
      style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-dep-icon" />
      <div className="nm-dep-box-body">
        {title !== undefined && <strong>{title}</strong>}
        {text !== undefined && <span>{text}</span>}
        {children}
      </div>
      {onDismiss !== undefined && (
        <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.closeNotice} onClick={onDismiss}>
          <IconX size={14} aria-hidden="true" />
        </ActionIcon>
      )}
    </div>
  )
}

/**
 * The box of a request's answer that is not a job: a refusal (its title and
 * sentence; `children` holds an offer such as Replace), a 403 (Reload only
 * when it can help), a request without an answer, a refused Cancel.
 */
export function RequestNotice({ notice, onDismiss, children }: {
  notice: WatchlistNotice; onDismiss: () => void; children?: ReactNode
}) {
  switch (notice.kind) {
    case 'changed':
      return <Box level="success" text={notice.sentence} onDismiss={onDismiss} />
    case 'refusal':
      return <Box level="warning" title={notice.title} text={notice.detail} onDismiss={onDismiss}>{children}</Box>
    case 'denied':
      return (
        <Box level="danger" text={notice.sentence ?? RUN_WORDS.deniedFallback} onDismiss={onDismiss}>
          {notice.reload && (
            <div><Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button></div>
          )}
        </Box>
      )
    case 'failed':
      return <Box level="danger" text={OWN_WORDS.requestFailed} onDismiss={onDismiss} />
    case 'cancelRefused':
      return <Box level="warning" text={notice.detail} onDismiss={onDismiss} />
  }
}

/** The two live regions of one section: polite for progress and outcomes, assertive for refusals and failures. */
export function Regions({ label, polite, assertive }: { label: string; polite: ReactNode; assertive: ReactNode }) {
  return (
    <div className="nm-dep-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}
