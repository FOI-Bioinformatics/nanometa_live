import './preparation.css'

import { useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import {
  api, preparationQuery, type PrepRunStage, type PreparationResponse, type PreparationSearchText,
} from '../api/client'
import { keys, usePreparation } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { useAdoptRunningJobs } from '../watchlist/jobs'
import { DatabaseSection } from './DatabaseSection'
import { GenomeSection, type GenomeList } from './GenomeSection'
import { ImportGenomes } from './ImportGenomes'
import { JobRegions } from './notices'
import { PreparationTasksProvider } from './PreparationTasksProvider'
import { ReadinessList } from './ReadinessList'
import { StageList } from './StageList'
import { usePreparationTasksContext, type PreparationTasks } from './tasksContext'
import { OWN_WORDS } from './words'
import { usePreparationWrite } from './write'

/** A parameter's first value when it is a non-empty text (as the router's validatePreparationSearch). */
function firstText(raw: unknown): string | undefined {
  const value = Array.isArray(raw) ? raw[0] : raw
  return typeof value === 'string' && value !== '' ? value : undefined
}

/** The genome list and its page as the URL holds them, and the function that writes them. */
function usePreparationSearch(): [PreparationSearchText, (patch: PreparationSearchText) => void] {
  const raw = useSearch({ strict: false }) as Record<string, unknown>
  const navigate = useNavigate()
  const search = { genomes: firstText(raw.genomes), genome_page: firstText(raw.genome_page) }
  const write = (patch: PreparationSearchText) => {
    void navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, ...patch }) } as never)
  }
  return [search, write]
}

/**
 * The Preparation page of one answer: the Prepare sequence with its job, the
 * database with its profile override, the reference genomes and their
 * import. The page decides only which request to send; every level,
 * sentence and count is the server's. Each write's notice is drawn beside
 * the section that sent it.
 */
function PreparationBody({ view, stale, tasks }: { view: PreparationResponse; stale: Stale; tasks: PreparationTasks }) {
  const { runJob } = tasks
  const [, setSearch] = usePreparationSearch()
  const override = usePreparationWrite()
  const genomeWrite = usePreparationWrite()
  // Run All skips what is already done unless the operator says otherwise (Dash's default).
  const [skipExisting, setSkipExisting] = useState(true)
  const busy = runJob.running || runJob.pending !== null
  const run = (stage: PrepRunStage) => {
    runJob.clear()
    void runJob.start(() => api.preparationRun(stage, stage === 'all' ? skipExisting : undefined))
  }
  // The missing list is the server's default: it is not written into the URL.
  const show = (list: GenomeList) => setSearch({ genomes: list === 'missing' ? undefined : list, genome_page: undefined })
  const page = (n: number) => setSearch({ genome_page: n <= 1 ? undefined : String(n) })
  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      <StageList view={view} busy={busy} skipExisting={skipExisting} onSkipExisting={setSkipExisting} onRun={run} />
      <JobRegions follow={runJob} label={OWN_WORDS.runNotices} />
      <DatabaseSection
        database={view.database}
        waiting={override.pending !== null}
        onApply={(taxidsAreNcbi, nomenclature) =>
          void override.send('override', () => api.preparationOverride(taxidsAreNcbi, nomenclature))}
        onClear={() => void override.send('override', api.preparationOverrideClear)}
        notice={override.notice}
        onDismiss={override.dismiss}
      />
      <GenomeSection view={view} write={genomeWrite} downloadJob={tasks.downloadJob} onShow={show} onPage={page} />
      <ImportGenomes importJob={tasks.importJob} />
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
  const [search] = usePreparationSearch()
  const query = usePreparation(preparationQuery(search))
  const readiness = usePreparationWrite()
  useAdoptRunningJobs({ preparation: tasks.runJob, genome_download: tasks.downloadJob, genome_import: tasks.importJob })
  const check = () => void readiness.send('readiness', api.preparationReadinessCheck, [keys.readiness])
  return (
    <div className="nm-prep">
      <h1 className="nm-prep-title">{OWN_WORDS.page}</h1>
      <ReadinessList checking={readiness.pending !== null} onCheck={check}
        notice={readiness.notice} onDismiss={readiness.dismiss} />
      {/* The body places its own "Not current" mark. */}
      <QueryFrame query={query} errorText={OWN_WORDS.preparationError} marksStale>
        {(d, stale) => (d.state === 'error'
          ? <StateFrame state="error" errorText={d.message ?? OWN_WORDS.preparationError}>{null}</StateFrame>
          : <PreparationBody view={d} stale={stale} tasks={tasks} />)}
      </QueryFrame>
    </div>
  )
}
