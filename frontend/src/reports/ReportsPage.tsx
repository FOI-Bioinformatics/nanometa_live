import './reports.css'

import { VisuallyHidden } from '@mantine/core'

import type { ReportsResponse } from '../api/client'
import { useReports } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StateFrame } from '../components/StateFrame'
import { AssemblyPanel } from './AssemblyPanel'
import { PerformancePanel } from './PerformancePanel'
import { reportsFrameKey } from './frameKey'
import { MultiqcEmbed, PipelineReportsCard } from './PipelineReports'
import { TaxpastaPanel } from './TaxpastaPanel'
import { OWN_WORDS, WORDS } from './words'

type View = NonNullable<ReportsResponse['view']>

/**
 * The parts of the page, in the order of the current interface: the Live
 * Performance card (a real-time run only), the standardized abundance table
 * (when the pipeline wrote profiles), the assembly card (always), the
 * pipeline reports card (always) and the embedded MultiQC report (when it
 * exists). `frameKey` names the embedded report's document (results folder
 * and the MultiQC file's content stamp, `reportsFrameKey`); the frame is
 * loaded again when it changes, and only then.
 */
export function ReportsLoaded({ view, frameKey }: { view: View; frameKey: string }) {
  return (
    <>
      {view.performance ? <PerformancePanel performance={view.performance} /> : null}
      {view.taxpasta ? <TaxpastaPanel taxpasta={view.taxpasta} /> : null}
      <AssemblyPanel assembly={view.assembly} />
      <PipelineReportsCard reports={view.pipeline_reports} note={view.pipeline_reports_note} />
      <MultiqcEmbed reports={view.pipeline_reports} multiqcKey={view.multiqc_key} frameKey={frameKey} />
    </>
  )
}

/**
 * The Reports page, from GET /reports. It covers the whole run and does not
 * follow the selected sample. A page the server could not build is its
 * `error` sentence; a page not current keeps its content under one "Not
 * current" mark, with the time it was received.
 */
export function ReportsPage() {
  return (
    <div className="nm-reports">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      <ReportsBody />
    </div>
  )
}

/** The page's content in the states of its query, without the page's h1 (the catalogue draws it so). */
export function ReportsBody() {
  const query = useReports()
  return (
    <QueryFrame query={query} errorText={OWN_WORDS.reportsError}>
      {(d) => (d.view === null
        ? <StateFrame state="error" errorText={d.error ?? OWN_WORDS.reportsError}>{null}</StateFrame>
        : <ReportsLoaded view={d.view} frameKey={reportsFrameKey(d.results_dir, d.view)} />)}
    </QueryFrame>
  )
}
