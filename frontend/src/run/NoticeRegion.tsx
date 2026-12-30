import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import { ApiError } from '../api/client'
import { isGone, useJob } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { JOB_STYLES, runLevelStyle } from '../theme/tone'
import { page, useRunActions, type Notice } from './context'
import { OWN_WORDS, WORDS } from './words'

type Style = { bg: string; border: string; fg: string; Icon: (typeof JOB_STYLES)['done']['Icon'] }

function NoticeBox({ style, title, text, children }:
  { style: Style; title?: string; text: string | null; children?: ReactNode }) {
  const run = useRunActions()
  return (
    <div className="nm-run-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-run-notice-icon" />
      <div className="nm-run-notice-body">
        {title !== undefined && <strong>{title}</strong>}
        {text !== null && <span className="nm-run-message">{text}</span>}
        {children}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.dismiss} onClick={run.dismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

function noticeBox(notice: Notice): ReactNode {
  switch (notice.kind) {
    case 'refusal':
      return <NoticeBox style={runLevelStyle(notice.refusal.level)} title={notice.refusal.title} text={notice.refusal.message} />
    case 'denied':
      return (
        <NoticeBox style={runLevelStyle('danger')} text={notice.sentence ?? OWN_WORDS.deniedFallback}>
          {notice.reload && <Button size="xs" variant="default" onClick={() => page.reload()}>{OWN_WORDS.reload}</Button>}
        </NoticeBox>
      )
    case 'failed':
      return <NoticeBox style={runLevelStyle('danger')} text={OWN_WORDS.requestFailed} />
    case 'cancelled':
      return <NoticeBox style={runLevelStyle('info')} title={WORDS.cancelledTitle} text={WORDS.cancelledMessage} />
  }
}

/** The job this page follows: its progress text while it runs, its outcome once it ended. */
function JobNotice({ id }: { id: string }) {
  const query = useJob(id)
  const error = query.error
  const errorText = error instanceof ApiError && error.detail !== null ? error.detail : OWN_WORDS.jobUnreadable
  // A job the server no longer keeps (a restart, or pruned): its last text is
  // no longer true, so the server's sentence replaces it.
  if (isGone(error)) return <NoticeBox style={runLevelStyle('info')} text={errorText} />
  return (
    <QueryFrame query={query} inline staleMark="compact" errorText={errorText}>
      {(job) => {
        if (job.ended_at === null) {
          return job.progress_text === null ? null : <NoticeBox style={JOB_STYLES.running} text={job.progress_text} />
        }
        return job.outcome_text === null ? null : (
          <NoticeBox style={job.state === 'failed' ? JOB_STYLES.failed : JOB_STYLES.done} text={job.outcome_text} />
        )
      }}
    </QueryFrame>
  )
}

/**
 * The run control's outcomes, drawn over the foot of the window. Two live regions are always
 * present, so that a change is announced: a polite one (a job's progress and
 * outcome, a cancelled collision) and an assertive one (a refusal, a
 * refused or failed request, a job that failed). Every sentence is the
 * server's, except the page's own words for a request that got no answer.
 */
export function NoticeRegion() {
  const run = useRunActions()
  const job = useJob(run.jobId)
  let polite: ReactNode = null
  let assertive: ReactNode = null
  if (run.notice !== null) {
    if (run.notice.kind === 'cancelled') polite = noticeBox(run.notice)
    else assertive = noticeBox(run.notice)
  } else if (run.jobId !== null) {
    const content = <JobNotice id={run.jobId} />
    if (job.data?.state === 'failed') assertive = content
    else polite = content
  }
  return (
    <div className="nm-run-notices">
      <div role="status" aria-live="polite" aria-label={OWN_WORDS.notices}>{polite}</div>
      <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.notices}>{assertive}</div>
    </div>
  )
}
