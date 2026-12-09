// The verification of a bundle (Dash's "Verify Bundle (dry run)"): the
// checks the import would make (manifest, recorded export warnings,
// checksums, database hash, tool versions, platform) without installing
// anything, as a cancellable job. It reads the bundle and the Kraken2 folder
// of the import section's fields; the Kraken2 folder is optional for it.
// Whether the bundle is safe, importable with warnings or not importable is
// the server's: the job's outcome and its details' blockers and warnings.

import { Button } from '@mantine/core'

import { api, type DeploymentDetail, type JobView } from '../api/client'
import { JobRegions, TextList } from './JobRegions'
import type { DeploymentJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/** A verification that ended: what stops an import (with Dash's advice), then the warnings. */
function VerifyDetails({ detail }: { detail: DeploymentDetail }) {
  const blocked = detail.blockers.length > 0
  return (
    <>
      {blocked && (
        <>
          <TextList lead={WORDS.notImportable} label={OWN_WORDS.verifyBlockers} items={detail.blockers} />
          <p className="nm-dep-line">{WORDS.fixIssues}</p>
        </>
      )}
      <TextList lead={blocked ? undefined : WORDS.importableWithWarnings} label={OWN_WORDS.bundleWarnings}
        items={detail.warnings} />
    </>
  )
}

/**
 * A verification's level: failed or not importable a danger, importable
 * with warnings a caution, safe plain (green is reserved for an earned ALL
 * CLEAR), and information while its details are not read.
 */
function verifyLevel(job: JobView, detail: DeploymentDetail | undefined): string {
  if (job.state === 'failed') return 'danger'
  if (job.state !== 'done' || detail === undefined) return 'info'
  if (detail.blockers.length > 0) return 'danger'
  return detail.warnings.length > 0 ? 'warning' : 'success'
}

/** The verification's live regions, also drawn when the page's view could not be read. */
export function VerifyRegions({ follow }: { follow: DeploymentJob }) {
  return (
    <JobRegions label={OWN_WORDS.verifyNotices} follow={follow} detailsOf="ended" level={verifyLevel}
      details={(detail) => <VerifyDetails detail={detail} />} />
  )
}

export function VerifySection({ bundle, krakenDb, busy, verifyJob }: {
  /** The bundle file and the Kraken2 folder of the import section's fields, as typed. */
  bundle: string
  krakenDb: string
  /** A deployment job of this page runs or is asked for. */
  busy: boolean
  verifyJob: DeploymentJob
}) {
  const verify = () => {
    verifyJob.clear()
    const kraken = krakenDb.trim()
    void verifyJob.start(() => api.deploymentVerify({ bundle: bundle.trim(), kraken_db: kraken === '' ? null : kraken }))
  }
  return (
    <div className="nm-dep-verify">
      <div>
        <Button size="xs" variant="default" disabled={busy || bundle.trim() === ''} onClick={verify}>
          {WORDS.verify}
        </Button>
      </div>
      <p className="nm-dep-help">{OWN_WORDS.verifyHelp}</p>
      <VerifyRegions follow={verifyJob} />
    </div>
  )
}
