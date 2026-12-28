// The live regions of one deployment job (an export, a verification, an
// import): the request's answer (a refusal, a 403, no answer, a refused
// Cancel), the job's progress with Cancel while the job says it can be
// cancelled, and its end. The end is read in two parts: the job's short
// outcome (no path, readable from any computer) and, on this machine, its
// details (GET /deployment/jobs/{id}), which each section draws in its own
// way. A failed job is stated in the assertive region.

import { Button } from '@mantine/core'
import type { ReactNode } from 'react'

import type { DeploymentDetail, JobView } from '../api/client'
import { useDeploymentJobDetail } from '../api/queries'
import { errorText } from '../watchlist/jobs'
import { Box, Regions, RequestNotice } from './notices'
import type { DeploymentJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

export interface JobRegionsProps {
  /** The accessible name of the two regions. */
  label: string
  follow: DeploymentJob
  /** Whose details are read: `done` (an export's), or `ended` (done or failed). */
  detailsOf: 'done' | 'ended'
  /** The level of the ended job's box, from its record and, once read, its details. */
  level: (job: JobView, detail: DeploymentDetail | undefined) => string
  /** What the details add under the outcome. */
  details: (detail: DeploymentDetail, job: JobView) => ReactNode
  /** An offer drawn inside a refusal's box (the export's Replace). */
  refusalOffer?: ReactNode
}

export function JobRegions({ label, follow, detailsOf, level, details, refusalOffer }: JobRegionsProps) {
  const { job, running, ended, pending } = follow
  const state = job.data?.state
  const withDetails = ended && (state === 'done' || (detailsOf === 'ended' && state === 'failed'))
  const detail = useDeploymentJobDetail(follow.jobId, withDetails)
  let polite: ReactNode = null
  let assertive: ReactNode = null
  if (follow.notice !== null) {
    assertive = (
      <RequestNotice notice={follow.notice} onDismiss={follow.dismiss}>
        {follow.notice.kind === 'refusal' && refusalOffer}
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
        <Box level={level(data, detail.data)} text={data.outcome_text} onDismiss={follow.clear}>
          {withDetails && detail.data !== undefined && details(detail.data, data)}
        </Box>
      )
      if (data.state === 'failed') assertive = <>{assertive}{box}</>
      else polite = box
    }
  }
  return <Regions label={label} polite={polite} assertive={assertive} />
}

/** A list of the detail's texts under its accessible name, after a bold lead when there is one. */
export function TextList({ lead, label, items }: { lead?: string; label: string; items: readonly string[] }) {
  if (items.length === 0) return null
  return (
    <>
      {lead !== undefined && <p className="nm-dep-line"><strong>{lead.trim()}</strong></p>}
      <ul className="nm-dep-list" aria-label={label}>
        {items.map((item) => <li key={item}>{item}</li>)}
      </ul>
    </>
  )
}
