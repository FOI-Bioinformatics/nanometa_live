import './deployment.css'

import type { DeploymentResponse } from '../api/client'
import { useDeployment } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { useAdoptRunningJobs } from '../watchlist/jobs'
import { DeploymentTasksProvider } from './DeploymentTasksProvider'
import { ExportRegions } from './ExportOutcome'
import { ExportSection } from './ExportSection'
import { Box } from './notices'
import { useDeploymentTasksContext, type DeploymentTasks } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/**
 * The Deployment page of one answer: what runs on the installation, an
 * import that stopped partway, and the Export section. Every sentence about
 * the installation is the server's.
 */
function DeploymentBody({ view, stale, tasks }: { view: DeploymentResponse; stale: Stale; tasks: DeploymentTasks }) {
  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      {view.interrupted !== null && <Box level="danger" text={view.interrupted.sentence} />}
      {view.running !== null && !tasks.exportJob.running && <Box level="info" text={view.running.sentence} />}
      <ExportSection view={view} exportJob={tasks.exportJob} exportRequest={tasks.exportRequest} />
    </>
  )
}

/**
 * The Deployment page, from GET /deployment: bundle export (Dash's
 * Deployment tab). It is read again every 10 s while visible (an export or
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
  useAdoptRunningJobs({ bundle_export: tasks.exportJob })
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
      {/* The export's progress and Cancel do not wait for the view; without the
          form there is nothing to send again, so its outcome is stated only. */}
      {(query.data === undefined || query.data.state === 'error') && <ExportRegions follow={tasks.exportJob} />}
    </div>
  )
}
