// What the export section's live regions show: the request's answer (a
// refusal with its offer, a 403, no answer), the job's progress with Cancel,
// and its end. The end is read in two parts: the job's short outcome (no
// path, readable from any computer) and, on this machine, its details (GET
// /deployment/jobs/{id}): the written bundle's file, size and warnings, the
// critical problems, or the readiness warnings that wait for a confirmation.
// A confirmation is not a success: it is drawn as a caution and offers
// Dash's "I understand the bundle is incomplete" and "Export Incomplete
// Bundle" (the spec's "Export anyway"), which send the warnings' names.

import { Button, Checkbox } from '@mantine/core'
import { useState, type ReactNode } from 'react'

import type { DeploymentDetail, JobView } from '../api/client'
import { useDeploymentJobDetail } from '../api/queries'
import { errorText } from '../watchlist/jobs'
import { Box, Regions, RequestNotice } from './notices'
import type { DeploymentJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/** The confirmation of readiness warnings: the list, the acknowledgement and the second export. */
function Confirmation({ detail, waiting, onConfirm }: {
  detail: DeploymentDetail; waiting: boolean; onConfirm?: (names: string[]) => void
}) {
  const [understood, setUnderstood] = useState(false)
  return (
    <>
      <p className="nm-dep-line"><strong>{WORDS.setupIncomplete.trim()}</strong> {WORDS.notPrepared}</p>
      <ul className="nm-dep-list" aria-label={OWN_WORDS.warningsList}>
        {detail.needs_confirmation.map((w) => (
          <li key={w.name}><strong>{w.name}</strong>: {w.message}</li>
        ))}
      </ul>
      {onConfirm !== undefined && (
        <>
          <Checkbox size="xs" label={WORDS.understandIncomplete} checked={understood}
            onChange={(e) => setUnderstood(e.currentTarget.checked)} />
          <div>
            <Button size="xs" variant="default" disabled={!understood || waiting}
              onClick={() => onConfirm(detail.needs_confirmation.map((w) => w.name))}>
              {WORDS.exportIncomplete}
            </Button>
          </div>
        </>
      )}
    </>
  )
}

/** The details of an export that ended `done`, read on this machine. */
function Details({ detail, waiting, onConfirm }: {
  detail: DeploymentDetail; waiting: boolean; onConfirm?: (names: string[]) => void
}): ReactNode {
  if (detail.needs_confirmation.length > 0) {
    return <Confirmation detail={detail} waiting={waiting} onConfirm={onConfirm} />
  }
  if (detail.blockers.length > 0) {
    return (
      <>
        <p className="nm-dep-line"><strong>{WORDS.cannotExport.trim()}</strong> {WORDS.criticalFirst}</p>
        <ul className="nm-dep-list" aria-label={OWN_WORDS.blockersList}>
          {detail.blockers.map((b) => <li key={b}>{b}</li>)}
        </ul>
      </>
    )
  }
  return (
    <>
      {detail.path !== null && (
        <p className="nm-dep-line">{OWN_WORDS.bundleFile}: <span className="nm-dep-path">{detail.path}</span></p>
      )}
      {detail.size_text !== null && <p className="nm-dep-line">{OWN_WORDS.bundleSize}: <span>{detail.size_text}</span></p>}
      {detail.warnings.length > 0 && (
        <>
          <p className="nm-dep-line">{WORDS.mayBeIncomplete}</p>
          <ul className="nm-dep-list" aria-label={OWN_WORDS.exportWarnings}>
            {detail.warnings.map((w) => <li key={w}>{w}</li>)}
          </ul>
        </>
      )}
      {detail.notes.map((note) => <Box key={note.sentence} level={note.level} text={note.sentence} />)}
    </>
  )
}

/**
 * The level of an ended export. Failed is a danger; cancelled information;
 * done is a caution when it waits for a confirmation, was refused for
 * critical problems or wrote a bundle with warnings, plain when it wrote a
 * bundle without, and information while its details are not read (on
 * another computer, the short outcome alone).
 */
function endLevel(job: JobView, detail: DeploymentDetail | undefined): string {
  if (job.state === 'failed') return 'danger'
  if (job.state !== 'done' || detail === undefined) return 'info'
  if (detail.blockers.length > 0) return 'danger'
  if (detail.needs_confirmation.length > 0 || detail.warnings.length > 0) return 'warning'
  return 'success'
}

export function ExportRegions({ follow, offer = false, onReplace, onConfirm }: {
  follow: DeploymentJob
  /** An exists refusal offers to send the export again, replacing the file (with onReplace). */
  offer?: boolean
  onReplace?: () => void
  /** Sends the export again with the warnings' names; without it the warnings are listed only. */
  onConfirm?: (names: string[]) => void
}) {
  const { job, running, ended, pending } = follow
  const done = ended && job.data?.state === 'done'
  const detail = useDeploymentJobDetail(follow.jobId, done)
  let polite: ReactNode = null
  let assertive: ReactNode = null
  if (follow.notice !== null) {
    assertive = (
      <RequestNotice notice={follow.notice} onDismiss={follow.dismiss}>
        {offer && onReplace !== undefined && follow.notice.kind === 'refusal' && (
          <div>
            <Button size="xs" variant="default" disabled={pending !== null} onClick={onReplace}>
              {OWN_WORDS.replaceOffer}
            </Button>
          </div>
        )}
      </RequestNotice>
    )
  }
  if (running) {
    const text = job.data?.progress_text ?? (job.isError ? errorText(job.error, OWN_WORDS.jobUnreadable) : null)
    polite = (
      <div className="nm-dep-job">
        {text !== null && <Box level="info" text={text} />}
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
      polite = <Box level="info" text={errorText(job.error, OWN_WORDS.jobUnreadable)} onDismiss={follow.clear} />
    } else if (data.outcome_text !== null) {
      const box = (
        <Box level={endLevel(data, detail.data)} text={data.outcome_text} onDismiss={follow.clear}>
          {done && detail.data !== undefined
            && <Details detail={detail.data} waiting={pending !== null} onConfirm={onConfirm} />}
        </Box>
      )
      if (data.state === 'failed') assertive = <>{assertive}{box}</>
      else polite = box
    }
  }
  return <Regions label={OWN_WORDS.exportNotices} polite={polite} assertive={assertive} />
}
