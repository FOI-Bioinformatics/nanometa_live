import './preparation.css'

import { useState } from 'react'

import { api, type PrepRunStage, type PreparationResponse } from '../api/client'
import { keys, usePreparation } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { useAdoptRunningJobs } from '../watchlist/jobs'
import { DatabaseSection } from './DatabaseSection'
import { JobRegions, NoticeRegions } from './notices'
import { PreparationTasksProvider } from './PreparationTasksProvider'
import { ReadinessList } from './ReadinessList'
import { StageList } from './StageList'
import { usePreparationTasksContext, type PreparationTasks } from './tasksContext'
import { OWN_WORDS } from './words'
import { usePreparationWrite, type PreparationWrite } from './write'

/**
 * The Preparation page of one answer: the Prepare sequence with its job,
 * and the database with its profile override. The page decides only which
 * request to send; every level, sentence and count is the server's.
 */
function PreparationBody({ view, stale, write, tasks }: {
  view: PreparationResponse; stale: Stale; write: PreparationWrite; tasks: PreparationTasks
}) {
  const { runJob } = tasks
  // Run All skips what is already done unless the operator says otherwise (Dash's default).
  const [skipExisting, setSkipExisting] = useState(true)
  const busy = runJob.running || runJob.pending !== null
  const run = (stage: PrepRunStage) => {
    runJob.clear()
    void runJob.start(() => api.preparationRun(stage, stage === 'all' ? skipExisting : undefined))
  }
  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      <StageList view={view} busy={busy} skipExisting={skipExisting} onSkipExisting={setSkipExisting} onRun={run} />
      <JobRegions follow={runJob} label={OWN_WORDS.runNotices} />
      <DatabaseSection
        database={view.database}
        waiting={write.pending !== null}
        onApply={(taxidsAreNcbi, nomenclature) =>
          void write.send('override', () => api.preparationOverride(taxidsAreNcbi, nomenclature))}
        onClear={() => void write.send('override', api.preparationOverrideClear)}
      />
    </>
  )
}

/**
 * The Preparation page, from GET /preparation: the readiness checklist, the
 * Prepare sequence and the database. It is read again every 10 s while
 * visible (a change made in Dash or by the command line announces no
 * event), when a job ends and when the configuration or the watchlist
 * changes (D10).
 */
export function PreparationPage() {
  // The shell holds the jobs for every page; outside it (a page rendered
  // alone) the page holds its own.
  return usePreparationTasksContext() === null
    ? <PreparationTasksProvider><PreparationPageBody /></PreparationTasksProvider>
    : <PreparationPageBody />
}

function PreparationPageBody() {
  const tasks = usePreparationTasksContext()
  if (tasks === null) throw new Error('PreparationPageBody needs a PreparationTasksProvider')
  const query = usePreparation('')
  const write = usePreparationWrite()
  useAdoptRunningJobs({ preparation: tasks.runJob })
  const check = () => void write.send('readiness', api.preparationReadinessCheck, [keys.readiness])
  return (
    <div className="nm-prep">
      <h1 className="nm-prep-title">{OWN_WORDS.page}</h1>
      <NoticeRegions notice={write.notice} label={OWN_WORDS.notices} onDismiss={write.dismiss} />
      <ReadinessList checking={write.pending !== null} onCheck={check} />
      {/* The body places its own "Not current" mark. */}
      <QueryFrame query={query} errorText={OWN_WORDS.preparationError} marksStale>
        {(d, stale) => (d.state === 'error'
          ? <StateFrame state="error" errorText={d.message ?? OWN_WORDS.preparationError}>{null}</StateFrame>
          : <PreparationBody view={d} stale={stale} write={write} tasks={tasks} />)}
      </QueryFrame>
    </div>
  )
}
