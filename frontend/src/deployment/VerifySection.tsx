// The verification of a bundle (Dash's "Verify Bundle (dry run)"): the
// checks the import would make (manifest, recorded export warnings,
// checksums, database hash, tool versions, platform) without installing
// anything, as a cancellable job. It reads the bundle and the Kraken2 folder
// of the import section's fields; the Kraken2 folder is optional for it.
// Whether the bundle is safe, importable with warnings or not importable is
// the server's: the job's outcome and its details' blockers and warnings.

import { Button } from '@mantine/core'

import { api, type DeploymentDetail, type DeploymentVerifyRequest, type JobView } from '../api/client'
import { JobRegions, TextList } from './JobRegions'
import type { DeploymentJob, DeploymentTasks } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/** One path the verification read, after its label. */
function Checked({ label, path }: { label: string; path: string }) {
  return <p className="nm-dep-line">{label}: <span className="nm-dep-path">{path}</span></p>
}

/** A verification that ended: what it read, what stops an import (with Dash's advice), then the warnings. */
function VerifyDetails({ detail, sent }: { detail: DeploymentDetail; sent: DeploymentVerifyRequest | null }) {
  const blocked = detail.blockers.length > 0
  return (
    <>
      {detail.path !== null && <Checked label={OWN_WORDS.bundleFile} path={detail.path} />}
      {sent !== null && <Checked label={OWN_WORDS.folderChecked} path={sent.kraken_db ?? OWN_WORDS.noFolderChecked} />}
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
export function VerifyRegions({ follow, sent }: {
  follow: DeploymentJob
  /** What it was asked to check; null when this tab does not know. */
  sent: DeploymentVerifyRequest | null
}) {
  return (
    <JobRegions label={OWN_WORDS.verifyNotices} follow={follow} detailsOf="ended" level={verifyLevel}
      details={(detail) => <VerifyDetails detail={detail} sent={sent} />} />
  )
}

export function VerifySection({ bundle, krakenDb, busy, tasks }: {
  /** The bundle file and the Kraken2 folder of the import section's fields, as typed. */
  bundle: string
  krakenDb: string
  /** A deployment job of this page runs or is asked for. */
  busy: boolean
  tasks: DeploymentTasks
}) {
  const { verifyJob } = tasks
  const verify = () => {
    verifyJob.clear()
    const kraken = krakenDb.trim()
    const request = { bundle: bundle.trim(), kraken_db: kraken === '' ? null : kraken }
    tasks.sendVerify(request)
    void verifyJob.start(() => api.deploymentVerify(request))
  }
  return (
    <div className="nm-dep-verify">
      <div>
        <Button size="xs" variant="default" disabled={busy || bundle.trim() === ''} onClick={verify}>
          {WORDS.verify}
        </Button>
      </div>
      <p className="nm-dep-help">{OWN_WORDS.verifyHelp}</p>
      <VerifyRegions follow={verifyJob} sent={tasks.verifySent} />
    </div>
  )
}
