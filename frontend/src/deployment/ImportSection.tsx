// The Import section of the Deployment page (Dash's Import Bundle card):
// the bundle file (typed or chosen in the folder browser's bundle mode), the
// Kraken2 database folder (from the configuration's, the folder browser or
// typed; the database is not in the bundle), Force, Verify (a dry run) and
// Import, which starts a job cancellable until its copy begins. An import
// refused during an analysis says why before Import is pressed. Every
// sentence about the bundle and the installation is the server's: the
// outcome, the items to act on, the warnings, the restart note and the
// adoption's notes; the Preparation stages a database mismatch points at
// are named by the server too.

import { Button, Checkbox, TextInput } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { IconFolderOpen } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState } from 'react'

import { api, type DeploymentDetail, type DeploymentResponse, type JobView } from '../api/client'
import { useDeploymentDefaults } from '../api/queries'
import { FolderDialog } from '../components/FolderDialog'
import { stageAnchor } from '../preparation/outcome'
import { JobRegions, TextList } from './JobRegions'
import { Box } from './notices'
import { useDefaultedField } from './defaultedField'
import type { DeploymentJob, DeploymentTasks } from './tasksContext'
import { VerifySection } from './VerifySection'
import { OWN_WORDS, WORDS } from './words'

/** An import that ended: the items to act on with their stages, the warnings, the restart note, the notes. */
function ImportDetails({ detail, job }: { detail: DeploymentDetail; job: JobView }) {
  return (
    <>
      <TextList lead={WORDS.actionRequired} label={OWN_WORDS.actionItems} items={detail.action_items} />
      {detail.stage_links.length > 0 && (
        <>
          <p className="nm-dep-line">{OWN_WORDS.rebuildStages}</p>
          <ul className="nm-dep-list">
            {detail.stage_links.map((l) => (
              <li key={l.stage}>
                <Link to="/preparation" hash={stageAnchor(l.stage)} search={(prev) => prev}>{l.label}</Link>
              </li>
            ))}
          </ul>
        </>
      )}
      <TextList lead={WORDS.warningsLabel} label={OWN_WORDS.bundleWarnings} items={detail.warnings} />
      {detail.restart_note !== null && <p className="nm-dep-line">{detail.restart_note}</p>}
      {detail.notes.map((note) => <Box key={note.sentence} level={note.level} text={note.sentence} />)}
      {job.state === 'done' && (
        <p className="nm-dep-line"><strong>{WORDS.nextStepsLabel.trim()}</strong> {OWN_WORDS.nextSteps}</p>
      )}
    </>
  )
}

/**
 * An import's level: failed a danger, done with items to act on, warnings
 * or an adoption note that is not information a caution (never drawn as
 * done; the server counts such a note among the items to act on), done
 * without plain, and information while its details are not read or when it
 * was cancelled.
 */
function importLevel(job: JobView, detail: DeploymentDetail | undefined): string {
  if (job.state === 'failed') return 'danger'
  if (job.state !== 'done' || detail === undefined) return 'info'
  const toActOn = detail.action_items.length > 0 || detail.warnings.length > 0
    || detail.notes.some((n) => n.level !== 'info')
  return toActOn ? 'warning' : 'success'
}

/** The import's live regions, also drawn when the page's view could not be read. */
export function ImportRegions({ follow }: { follow: DeploymentJob }) {
  return (
    <JobRegions label={OWN_WORDS.importNotices} follow={follow} detailsOf="ended" level={importLevel}
      details={(detail, job) => <ImportDetails detail={detail} job={job} />} />
  )
}

/** The Kraken2 folder starts from the configuration's database, once it is read; a field changed before then is kept. */
function useKrakenDefault(): [string, (value: string) => void] {
  return useDefaultedField(useDeploymentDefaults().data?.kraken_db)
}

/** The folder of a typed bundle path, where the bundle browser starts (undefined: the home folder). */
function folderOf(path: string): string | undefined {
  const cut = path.trim().lastIndexOf('/')
  if (cut < 0) return undefined
  return cut === 0 ? '/' : path.trim().slice(0, cut)
}

type Browsing = 'bundle' | 'kraken' | null

export function ImportSection({ view, busy, tasks, importJob }: {
  view: DeploymentResponse
  /** A deployment job of this page runs or is asked for: one runs at a time. */
  busy: boolean
  /** The page's jobs: the verification reads this section's fields. */
  tasks: DeploymentTasks
  importJob: DeploymentJob
}) {
  const heading = useId()
  const [bundle, setBundle] = useState('')
  const [kraken, setKraken] = useKrakenDefault()
  const [force, setForce] = useState(false)
  const [browsing, setBrowsing] = useState<Browsing>(null)
  // The folder browser is unmounted when it closes, so Mantine returns no
  // focus from it: the Browse button that opened it takes it back.
  const returnTo = useRef<HTMLElement | null>(null)
  useEffect(() => {
    if (browsing !== null || returnTo.current === null) return
    const target = returnTo.current
    returnTo.current = null
    if (target.isConnected) target.focus()
  }, [browsing])
  const browse = (target: HTMLElement, what: Browsing) => { returnTo.current = target; setBrowsing(what) }
  const close = () => setBrowsing(null)

  // A verification says something about the bundle and folder it read: its
  // outcome goes when either field names another. One that still runs is
  // kept, and names what it read when it ends.
  const { verifyJob } = tasks
  const changed = (was: string, value: string) => {
    if (was.trim() === value.trim() || verifyJob.running || verifyJob.pending !== null) return
    verifyJob.clear()
    verifyJob.dismiss()
  }
  const chooseBundle = (value: string) => { changed(bundle, value); setBundle(value) }
  const chooseKraken = (value: string) => { changed(kraken, value); setKraken(value) }

  const runImport = () => {
    importJob.clear()
    void importJob.start(() => api.deploymentImport({ bundle: bundle.trim(), kraken_db: kraken.trim(), force }))
  }
  const refused = view.import_refused

  return (
    <section className="nm-dep-section" aria-labelledby={heading}>
      <h2 id={heading} className="nm-dep-heading">{WORDS.importTitle}</h2>
      <p className="nm-dep-help">{WORDS.importHelp}</p>
      <div className="nm-dep-path-row">
        <TextInput className="nm-dep-path-input" size="xs" label={WORDS.bundlePath} placeholder={WORDS.bundlePlaceholder}
          value={bundle} onChange={(e) => chooseBundle(e.currentTarget.value)} />
        <Button size="xs" variant="default" aria-label={WORDS.browseBundle} title={WORDS.browseBundle}
          onClick={(e) => browse(e.currentTarget, 'bundle')}>
          <IconFolderOpen size={16} aria-hidden="true" />
        </Button>
      </div>
      <div className="nm-dep-path-row">
        <TextInput className="nm-dep-path-input" size="xs" label={WORDS.speciesDb} placeholder={WORDS.krakenPlaceholder}
          value={kraken} onChange={(e) => chooseKraken(e.currentTarget.value)} />
        <Button size="xs" variant="default" aria-label={WORDS.browseKraken} title={WORDS.browseKraken}
          onClick={(e) => browse(e.currentTarget, 'kraken')}>
          <IconFolderOpen size={16} aria-hidden="true" />
        </Button>
      </div>
      <p role="note" className="nm-dep-note">{WORDS.krakenNote}</p>
      <Checkbox size="xs" label={WORDS.force} checked={force} onChange={(e) => setForce(e.currentTarget.checked)} />
      {refused !== null && <p className="nm-dep-line">{refused}</p>}
      <div>
        <Button size="xs" disabled={busy || refused !== null || bundle.trim() === '' || kraken.trim() === ''}
          onClick={runImport}>
          {WORDS.importTitle}
        </Button>
      </div>
      <ImportRegions follow={importJob} />
      <VerifySection bundle={bundle} krakenDb={kraken} busy={busy} tasks={tasks} />
      {browsing === 'bundle' && (
        <FolderDialog mode="bundle" start={folderOf(bundle)}
          onSelect={(path) => { chooseBundle(path); close() }} onClose={close} />
      )}
      {browsing === 'kraken' && (
        <FolderDialog field="kraken_db" start={kraken.trim() === '' ? undefined : kraken.trim()}
          onSelect={(path) => { chooseKraken(path); close() }} onClose={close} />
      )}
    </section>
  )
}
