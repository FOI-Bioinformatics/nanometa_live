// What the export section's live regions show (JobRegions): the request's
// answer (a refusal with its Replace offer), the job's progress with Cancel,
// and its end with, on this machine, its details: the written bundle's file,
// size and warnings, why the export stopped before its readiness check (not
// enough free space, or the engine's prerequisites), the critical problems,
// or the readiness warnings that wait for a confirmation.
// A confirmation is not a success: it is drawn as a caution and offers
// Dash's "I understand the bundle is incomplete" and "Export Incomplete
// Bundle" (the spec's "Export anyway"), which send the warnings' names.

import { Button, Checkbox } from '@mantine/core'
import { useState, type ReactNode } from 'react'

import type { DeploymentDetail, JobView } from '../api/client'
import { JobRegions } from './JobRegions'
import { Box } from './notices'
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
  if (detail.refusal !== null) {
    // Dash's alert: "Cannot export: <sentence>".
    return <p className="nm-dep-line"><strong>{WORDS.cannotExport.trim()}</strong> {detail.refusal}</p>
  }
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
 * done is a danger when it stopped for free space, a prerequisite or
 * critical problems, a caution when it waits for a confirmation or wrote a
 * bundle with warnings, plain when it wrote a bundle without, and
 * information while its details are not read (on another computer, the
 * short outcome alone).
 */
function endLevel(job: JobView, detail: DeploymentDetail | undefined): string {
  if (job.state === 'failed') return 'danger'
  if (job.state !== 'done' || detail === undefined) return 'info'
  if (detail.refusal !== null || detail.blockers.length > 0) return 'danger'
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
  const waiting = follow.pending !== null
  return (
    <JobRegions label={OWN_WORDS.exportNotices} follow={follow} detailsOf="done" level={endLevel}
      details={(detail) => <Details detail={detail} waiting={waiting} onConfirm={onConfirm} />}
      refusalOffer={offer && onReplace !== undefined && (
        <div>
          <Button size="xs" variant="default" disabled={waiting} onClick={onReplace}>
            {OWN_WORDS.replaceOffer}
          </Button>
        </div>
      )} />
  )
}
