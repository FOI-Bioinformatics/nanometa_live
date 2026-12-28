import './deployment.css'

import type { DeploymentResponse } from '../api/client'
import { useDeployment } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { useAdoptRunningJobs } from '../watchlist/jobs'
import { DeploymentTasksProvider } from './DeploymentTasksProvider'
import { ExportRegions } from './ExportOutcome'
import { ExportSection } from './ExportSection'
import { ImportRegions, ImportSection } from './ImportSection'
import { Box } from './notices'
import { anyDeploymentJobBusy, useDeploymentTasksContext, type DeploymentTasks } from './tasksContext'
import { VerifyRegions } from './VerifySection'
import { OWN_WORDS, WORDS } from './words'

/**
 * The Deployment page of one answer: an import that stopped partway, what
 * runs on the installation, the Export section and the Import section with
 * its verification. Every sentence about the installation is the server's.
 * The server runs one deployment job at a time: while one of this page's
 * runs or is asked for, Export, Verify and Import wait, and the server's
 * running sentence, which names that job, is not shown.
 */
function DeploymentBody({ view, stale, tasks }: { view: DeploymentResponse; stale: Stale; tasks: DeploymentTasks }) {
  const busy = anyDeploymentJobBusy(tasks)
  const ownRunning = [tasks.exportJob, tasks.verifyJob, tasks.importJob].some((j) => j.running)
  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      {view.interrupted !== null && <Box level="danger" text={view.interrupted.sentence} />}
      {view.running !== null && !ownRunning && <Box level="info" text={view.running.sentence} />}
      <ExportSection view={view} busy={busy} exportJob={tasks.exportJob} exportRequest={tasks.exportRequest} />
      <ImportSection view={view} busy={busy} tasks={tasks} importJob={tasks.importJob} />
    </>
  )
}

/**
 * The Deployment page, from GET /deployment: bundle export, verification
 * and import (Dash's Deployment tab). It is read again every 10 s while visible (an export or
 * an import started in Dash or by the command line announces no event),
 * when a deployment job ends, when the run status changes and when the
 * configuration changes.
 */
export function DeploymentPage() {
  // The shell holds the jobs for every page; outside it (a page rendered
  // alone) the page holds its own.
  return useDeploymentTasksContext() === null
    ? <DeploymentTasksProvider><DeploymentPageBody /></DeploymentTasksProvider>
    : <DeploymentPageBody />
}

function DeploymentPageBody() {
  const tasks = useDeploymentTasksContext()
  if (tasks === null) throw new Error('DeploymentPageBody needs a DeploymentTasksProvider')
  const query = useDeployment()
  useAdoptRunningJobs({ bundle_export: tasks.exportJob, bundle_verify: tasks.verifyJob, bundle_import: tasks.importJob })
  return (
    <div className="nm-dep">
      <h1 className="nm-dep-title">{WORDS.page}</h1>
      <p className="nm-dep-help">{OWN_WORDS.pageHelp}</p>
      {/* The body places its own "Not current" mark. */}
      <QueryFrame query={query} errorText={OWN_WORDS.viewError} marksStale>
        {(d, stale) => (d.state === 'error'
          ? <StateFrame state="error" errorText={d.message ?? OWN_WORDS.viewError}>{null}</StateFrame>
          : <DeploymentBody view={d} stale={stale} tasks={tasks} />)}
      </QueryFrame>
      {/* The jobs' progress and Cancel do not wait for the view; without the
          forms there is nothing to send again, so their outcomes are stated only. */}
      {(query.data === undefined || query.data.state === 'error') && (
        <>
          <ExportRegions follow={tasks.exportJob} />
          <VerifyRegions follow={tasks.verifyJob} sent={tasks.verifySent} />
          <ImportRegions follow={tasks.importJob} />
        </>
      )}
    </div>
  )
}
