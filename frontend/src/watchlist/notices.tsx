// The box and the live regions that show the notice of a Watchlist write
// (outcome.ts). Every sentence is the server's, except the page's own words
// for a request that got no answer.

import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import type { JobView } from '../api/client'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import { errorText, type WatchlistJob } from './jobs'
import type { WatchlistNotice } from './outcome'
import { OWN_WORDS, WORDS } from './words'

export function NoticeBox({ level, title, text, onDismiss, children, closable = true }: {
  level: string; title?: string; text: string; onDismiss: () => void; children?: ReactNode; closable?: boolean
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
      {closable && (
        <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.closeNotice} onClick={onDismiss}>
          <IconX size={14} aria-hidden="true" />
        </ActionIcon>
      )}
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
    case 'cancelRefused':
      return <NoticeBox level="warning" text={notice.detail} onDismiss={dismiss} />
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

/** The level of a job's end: a cancel is information, not a failure. */
function endLevel(state: JobView['state']): string {
  if (state === 'done') return 'success'
  if (state === 'cancelled') return 'info'
  return 'danger'
}

/**
 * The two live regions of one job and of the request that started it: the
 * job's progress (with Cancel when the job can be cancelled) and a done or
 * cancelled outcome politely; a refusal, a refused or failed request and a
 * failed job assertively. The job's outcome is closed with the box's close
 * control, which lets the job go.
 */
export function JobRegions({ follow, label, outcome, offer = null }: {
  follow: WatchlistJob; label: string
  /**
   * The job's end as the caller states it (the lookup's candidates), with
   * whether it is announced assertively; undefined: the job's outcome text.
   */
  outcome?: { node: ReactNode; urgent: boolean }
  /** A decision the request's answer asks for (the import's replace offer), announced assertively. */
  offer?: ReactNode
}) {
  const { job, running, ended, pending } = follow
  let polite: ReactNode = null
  const assertive: ReactNode[] = []
  if (offer !== null) assertive.push(<div key="offer">{offer}</div>)
  if (follow.notice !== null) {
    const box = noticeBox(follow.notice, follow.dismiss)
    if (follow.notice.kind === 'changed') polite = box
    else assertive.push(<div key="notice">{box}</div>)
  }
  if (running) {
    const text = job.data?.progress_text ?? (job.isError ? errorText(job.error, OWN_WORDS.jobUnreadable) : null)
    polite = (
      <div className="nm-wl-job">
        {text !== null && <NoticeBox level="info" text={text} onDismiss={() => {}} closable={false} />}
        {job.data?.cancellable === true && (
          <div>
            <Button size="xs" variant="default" disabled={pending !== null} onClick={() => void follow.cancel()}>
              {WORDS.cancel}
            </Button>
          </div>
        )}
      </div>
    )
  } else if (ended && outcome !== undefined) {
    if (outcome.urgent) assertive.push(<div key="outcome">{outcome.node}</div>)
    else polite = outcome.node
  } else if (ended) {
    const data = job.data
    if (data === undefined || job.isError) {
      polite = <NoticeBox level="info" text={errorText(job.error, OWN_WORDS.jobUnreadable)} onDismiss={follow.clear} />
    } else if (data.outcome_text !== null) {
      const box = <NoticeBox level={endLevel(data.state)} text={data.outcome_text} onDismiss={follow.clear} />
      if (data.state === 'failed') assertive.push(<div key="outcome">{box}</div>)
      else polite = box
    }
  }
  return (
    <div className="nm-wl-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}
