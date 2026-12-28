// The boxes and the live regions of the Preparation page: the notice of a
// write (outcome.ts) and the job a run follows. Every sentence is the
// server's, except the page's own words for a request that got no answer.

import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import type { JobView } from '../api/client'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import { errorText, type JobFollowView } from '../watchlist/jobs'
import type { PreparationNotice } from './outcome'
import { OWN_WORDS, WORDS } from './words'

export function NoticeBox({ level, title, text, onDismiss, children, closable = true }: {
  level: string; title?: string; text: string; onDismiss?: () => void; children?: ReactNode; closable?: boolean
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-prep-box" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-prep-icon" />
      <div className="nm-prep-box-body">
        {title !== undefined && <strong>{title}</strong>}
        <span>{text}</span>
        {children}
      </div>
      {closable && onDismiss !== undefined && (
        <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.closeNotice} onClick={onDismiss}>
          <IconX size={14} aria-hidden="true" />
        </ActionIcon>
      )}
    </div>
  )
}

function noticeBox(notice: PreparationNotice, dismiss: () => void): ReactNode {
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
  notice: PreparationNotice | null; label: string; onDismiss: () => void
}) {
  const polite = notice?.kind === 'changed' ? noticeBox(notice, onDismiss) : null
  const assertive = notice !== null && notice.kind !== 'changed' ? noticeBox(notice, onDismiss) : null
  return (
    <div className="nm-prep-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}

/**
 * The level of a job's end. A preparation that completed with warnings ends
 * `done` as one that completed without, so a done job is information, never
 * drawn as a success: its sentence says which it was, and each stage shows
 * its own level. A cancel is information too; a failure a caution.
 */
function endLevel(state: JobView['state']): string {
  return state === 'failed' ? 'danger' : 'info'
}

/**
 * The two live regions of one job and of the request that started it: the
 * job's progress (with Cancel when it can be cancelled) and a done or
 * cancelled outcome politely; a refusal (another preparation runs: it names
 * where, and no Cancel is offered for a job this page does not follow), a
 * refused or failed request and a failed job assertively.
 */
export function JobRegions({ follow, label }: { follow: JobFollowView; label: string }) {
  const { job, running, ended, pending } = follow
  let polite: ReactNode = null
  const assertive: ReactNode[] = []
  if (follow.notice !== null) {
    const box = noticeBox(follow.notice, follow.dismiss)
    if (follow.notice.kind === 'changed') polite = box
    else assertive.push(<div key="notice">{box}</div>)
  }
  if (running) {
    const text = job.data?.progress_text ?? (job.isError ? errorText(job.error, OWN_WORDS.jobUnreadable) : null)
    polite = (
      <div className="nm-prep-job">
        {text !== null && <NoticeBox level="info" text={text} closable={false} />}
        {job.data?.cancellable === true && (
          <div>
            <Button size="xs" variant="default" disabled={pending !== null} onClick={() => void follow.cancel()}>
              {WORDS.cancel}
            </Button>
          </div>
        )}
      </div>
    )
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
    <div className="nm-prep-notices">
      <div role="status" aria-live="polite" aria-label={label}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={label}>{assertive}</div>
    </div>
  )
}
