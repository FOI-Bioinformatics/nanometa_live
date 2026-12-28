// The catalogue's entries: every component in every state, drawn from the
// response fixtures the Python suite writes (tests/fixtures/api/, listed in
// index.json) and, where an entry says so, from a state set up here. The
// entries are built from the index, so a fixture added later appears without
// an edit to this file.

import type { QueryKey } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import {
  ApiError, type AlertSamplesResponse, type AlertsResponse, type NoticesResponse, type QcResponse, type ReportsResponse,
  type SamplesResponse, type TaxonomyResponse, type ValidationConsensusResponse, type ValidationCoverageResponse,
  type ValidationResponse, validationCoverageDetailQuery, validationQuery, validationReadsQuery,
} from '../api/client'
import type { Connection } from '../api/connection'
import { keys } from '../api/queries'
import { DashboardAlerts } from '../dashboard/AlertPanel'
import { DashboardFreshness } from '../dashboard/FreshnessBadge'
import { DashboardHelp } from '../dashboard/HelpDialog'
import { DashboardNotices } from '../dashboard/NoticeList'
import { DashboardRunTime } from '../dashboard/RunTimeTile'
import { DashboardSampleTable } from '../dashboard/SampleTable'
import { DashboardTiles } from '../dashboard/Tiles'
import { DashboardWaiting } from '../dashboard/WaitingBanner'
import type { ReportKind } from '../report/opening'
import { PathogenReportBody } from '../report/PathogenReportDialog'
import { AssemblyPanel } from '../reports/AssemblyPanel'
import { PerformancePanel } from '../reports/PerformancePanel'
import { MultiqcEmbed, PipelineReportsCard } from '../reports/PipelineReports'
import { ReportsBody } from '../reports/ReportsPage'
import { TaxpastaPanel } from '../reports/TaxpastaPanel'
import { ShellThroughput } from '../shell/ThroughputTile'
import { DashboardSamples } from '../dashboard/SampleList'
import { DashboardVerdict } from '../dashboard/VerdictBanner'
import { ConnectionNotice } from '../shell/ConnectionNotice'
import { HeaderStatus } from '../shell/HeaderStatus'
import { ReadinessBadge, ReadinessPanel } from '../shell/ReadinessBadge'
import { RunStateBadge } from '../shell/RunStateBadge'
import { SampleSelect } from '../shell/SampleSelect'
import { VerdictStrip } from '../shell/VerdictStrip'
import { fixture, index, type BodyOf } from '../test/fixtures'
import { Fixed, OpenOnMount, type Setup } from './fixed'
import { ExportMenu } from '../organisms/ExportMenu'
import { OrganismFilters } from '../organisms/OrganismFilters'
import { OrganismSummary } from '../organisms/OrganismSummary'
import { OrganismTable } from '../organisms/OrganismTable'
import { TopOrganisms } from '../organisms/TopOrganisms'
import { WatchedBanner } from '../organisms/WatchedBanner'
import { WatchedSection } from '../organisms/WatchedSection'
import { FreshnessPart, OrganismPart, OrganismsPageBody, type Wiring } from './OrganismParts'
import { ReportsPart } from './ReportsParts'
import { Guidance } from '../qc/Guidance'
import { QcCharts } from '../qc/QcCharts'
import { QcHelp } from '../qc/QcHelp'
import { QcStateNotice } from '../qc/QcPage'
import { QcSampleBreakdown } from '../qc/QcSampleTable'
import { QualityCards } from '../qc/QualityCards'
import { StageStrip } from '../qc/StageStrip'
import { TechnicalStats } from '../qc/TechnicalStats'
import { QcExportPart, QcPagePart, QcPart } from './QcParts'
import { RecordedTaxonomyFigures } from './PlotlyParts'
import { TaxonomyChart } from '../taxonomy/TaxonomyChart'
import { ControlsPart, HelpPart, TaxonomyPagePart, TaxonomyPart } from './TaxonomyParts'
import type { Stale } from '../components/StateFrame'
import { BatchControls } from '../validation/BatchControls'
import { BlastSummary } from '../validation/BlastSummary'
import { BlastTable } from '../validation/BlastTable'
import { appliedView } from '../validation/cards'
import { MatchQualityChart } from '../validation/MatchQualityChart'
import { ValidationBanner } from '../validation/ValidationHeader'
import { ValidationHelp } from '../validation/ValidationHelp'
import { WORDS as VALIDATION_WORDS } from '../validation/words'
import {
  CardsPart, CoverageDetailPart, OpenedSection, ReadsSection, UpdatingCoverageDetail, ValidationPagePart, ValidationPart,
  type CoverageResult,
} from './ValidationParts'

/**
 * content: at the Dashboard's content width, on the page background.
 * bar: in the banner at the top of every page, on its surface, full width.
 */
export type Width = 'content' | 'bar'

export interface Entry {
  /** `<component>/<fixture>`, or `<component>/<state>`; also the entry's anchor. */
  id: string
  group: string
  title: string
  /** What the entry is drawn from, in the catalogue's words. */
  source: string
  connection: Connection
  /** The catalogue's own note on the entry, shown outside its frame. */
  caption?: string
  width: Width
  render: () => ReactNode
}

export interface Group {
  id: string
  title: string
  description: string
}

/** The page's components: group id, title, description. Each has the four states of the page's query. */
const ORGANISM_PARTS: [string, string, string][] = [
  ['organisms-summary', 'Organism summary', 'The summary tiles above the results; a view with no rows says why instead of showing figures.'],
  ['organisms-watched-banner', 'Watched banner', 'The line above the page that counts watched organisms with reads. Nothing is drawn without a banner.'],
  ['organisms-freshness', 'Age of the last data', 'The age of the last data of each sample, shown when there are two or more samples.'],
  ['organisms-export', 'Export menu', 'The export of the selected rows; disabled, with its reason, while the view has no rows or is not current.'],
  ['organisms-watched', 'Watched organisms', 'The watched organisms with reads, as cards, and the closed list of those not detected.'],
  ['organisms-top', 'Top organisms', 'The cards of the most abundant organisms among the rows the filters select.'],
  ['organisms-filters', 'Advanced filters', 'The rank, minimum reads and card count controls; they change the rows drawn and send no request.'],
  ['organisms-table', 'Detailed data table', 'Every selected row, 25 to a page.'],
]

/** The Reports page's parts: group id, title, description. Each has the four states of the page's query. */
const REPORTS_PARTS: [string, string, string][] = [
  ['reports-performance', 'Live Performance card', 'The read rate and its trend during a real-time run; not drawn for a batch run.'],
  ['reports-taxpasta', 'Standardized abundance card', 'The abundance table across samples, when the pipeline wrote profiles.'],
  ['reports-assembly', 'Assembly card', 'The assembly card: off, awaiting, declined, failed or produced, with its depth.'],
  ['reports-pipeline', 'Pipeline reports card', 'The pipeline\'s own report files, each with a link to open it in a new tab.'],
  ['reports-multiqc', 'Embedded MultiQC report', 'The MultiQC report in a sandboxed frame, when the pipeline wrote one; in these examples the frame shows a blank page.'],
]

/** The Quality Control page's parts: group id, title, description. Each has the four states of the page's query. */
const QC_PARTS: [string, string, string][] = [
  ['qc-stage-strip', 'Stage strip', 'The reads before filtering, after filtering and classified, with the filter\'s change and the classification rate between them, and the age of the last data.'],
  ['qc-guidance', 'Guidance banner', 'The banner under the strip that says what the quality figures suggest. Nothing is drawn without guidance.'],
  ['qc-cards', 'Quality cards', 'The Base Quality and Read Statistics cards; a view without figures says why instead.'],
  ['qc-technical', 'Technical statistics', 'The ten lines of the read filtering, the removal reasons, the classification and the files, in a closed section. Opened on load for the catalogue; in the interface it opens when its heading is chosen.'],
  ['qc-export', 'Export QC Report', 'The link to the CSV of the selected view; disabled, with its reason, while the view shown is not current. It is drawn beside the view\'s frame, so it is there while the view loads or has failed. In these examples it leads to a blank page.'],
]

/** The Taxonomy page's parts: group id, title, description. */
const TAXONOMY_PARTS: [string, string, string][] = [
  ['taxonomy-controls', 'Chart settings', 'The view, colour, minimum reads, organisms per level and height controls, and the closed Advanced Settings; they show the settings the server applied. Changes send nothing in these examples.'],
  ['taxonomy-chart', 'Classification chart', 'The chart\'s title, caption, notes, figure and legend; the empty text when nothing is left to draw; the view\'s state when there is no chart. The previous chart stays under an Updating mark while new settings are requested.'],
  ['taxonomy-help', 'Taxonomy help section', 'The How to Read This Visualization section at the end of the page, of fixed text for the Sankey and for the Sunburst, closed at first. Opened on load for the catalogue in two entries.'],
]

/** The Validation page's parts: group id, title, description. Each has the four states of the page's query. */
const VALIDATION_PARTS: [string, string, string][] = [
  ['validation-banner', 'Scope banner', 'What the page covers: the scope, the sample filter with the scope line and the status thresholds with the criteria line, both as the API sends them; before the first answer they are left out.'],
  ['validation-batch', 'View choice', 'Cumulative (run so far) or Single batch, with the batch select; drawn only when the results folder holds per-batch files. A change sends nothing in these examples.'],
  ['validation-summary', 'Summary', 'The four status counts, the failure line when a check failed, the checks and species line and the reads line; a view without BLAST results states why instead (a diagnosis, BLAST Not Run, a sample without results).'],
  ['validation-cards', 'Result cards', 'One card per BLAST result under the filter, the sort and Export Report, at most 30 until Show all; drawn only when the view holds BLAST results. The filter and the sort are applied in the browser over the rows sent; in these examples the export leads to a blank page.'],
  ['validation-chart', 'Match % Distribution', 'The mean identity of each result as a bar, with its range and the reference line, in a closed Advanced section. Opened on load for the catalogue; in the interface it opens when its heading is chosen.'],
  ['validation-table', 'Detailed Results Table', 'One row per BLAST result under twelve columns, 25 to a page, sorted in the browser, in a closed Advanced section. Opened on load for the catalogue.'],
]

export const groups: Group[] = [
  { id: 'verdict-banner', title: 'Verdict banner',
    description: 'The verdict for all samples, in full, at the top of the Dashboard.' },
  { id: 'alert-panel', title: 'Alert panel',
    description: 'One card per watched organism above its alert threshold, on the Dashboard below the banner.' },
  { id: 'alert-samples', title: 'Samples behind "+N more"',
    description: 'The full sample list of one alert card, fetched when its "+N more" control is opened. Shown here with the first card of fixture alerts.capped_129 as the only card of the panel.' },
  { id: 'sample-list', title: 'Sample list',
    description: 'Every sample with its marks, on the Dashboard; choosing one sets the selected sample.' },
  { id: 'waiting-banner', title: 'Waiting banner',
    description: 'The line under the verdict banner while a run is active and no batch has been classified yet. It shares the figures\' request: its loading and error states are theirs, and it draws nothing then.' },
  { id: 'freshness-badge', title: 'Time since the results changed',
    description: 'How long ago the results last changed, beside the Help control above the figures. It shares the figures\' request and draws nothing while it loads or after it failed.' },
  { id: 'help-dialog', title: 'Help',
    description: 'The Dashboard\'s Help control; it opens a dialog of fixed text describing the page.' },
  { id: 'dashboard-tiles', title: 'Figures',
    description: 'Sequences Analyzed, Sample Quality, Organisms Found and Run Time for the selected sample; a view with no figures shows "--" and says why.' },
  { id: 'run-time-tile', title: 'Run Time figure',
    description: 'The Run Time figure, from the run status: a run in progress, starting, stopped and complete.' },
  { id: 'sample-table', title: 'Sample table',
    description: 'One row per sample with its figures and grade; choosing a row sets the selected sample.' },
  { id: 'notice-list', title: 'General alerts',
    description: 'The pipeline, quality and pathogen notices computed for the results folder, by group.' },
  { id: 'verdict-strip', title: 'Verdict strip',
    description: 'The verdict on one line, under the top bar on every page. Where it ends in an ellipsis, the full text is in its title (shown on hover) and in the banner.' },
  { id: 'connection-notice', title: 'Connection notice',
    description: 'How the page is kept current when it is not receiving events, directly above the verdict strip.' },
  { id: 'header', title: 'Run state and details',
    description: 'The run state badge and status in the top bar, and the details line under the verdict strip.' },
  { id: 'throughput-tile', title: 'Throughput',
    description: 'Reads and files per minute in the top bar, from the run status; it says so when data has stopped arriving during a run.' },
  { id: 'readiness-badge', title: 'Readiness badge and panel',
    description: 'The readiness badge in the top bar, and the panel it opens.' },
  { id: 'sample-select', title: 'Sample selector',
    description: 'The selected sample, in the top bar; the choice is kept in the URL.' },
  { id: 'organisms-page', title: 'Organisms page',
    description: 'The Organisms page of All Samples: its sections in order, for each response fixture. The empty entry is a response of a view with no rows; the unknown-sample entry is the server\'s answer HTTP 404.' },
  ...ORGANISM_PARTS.map(([id, title, description]) => ({ id, title, description })),
  { id: 'pathogen-report', title: 'Pathogen Report',
    description: 'The content of the Pathogen Report dialog, drawn here in the page instead of over it, for each response fixture. In the interface it opens from an alert card or an Organisms card.' },
  { id: 'reports-page', title: 'Reports page',
    description: 'The Reports page: its parts in order, for each response fixture. Report links in these examples open a blank page.' },
  ...REPORTS_PARTS.map(([id, title, description]) => ({ id, title, description })),
  { id: 'qc-page', title: 'Quality Control page',
    description: 'The Quality Control page of All Samples: its parts in order, for each response fixture, with the Sample Breakdown of fixture qc_samples.every_status. The charts and the technical statistics are closed, as on opening the page. The unknown-sample entry is the server\'s answer HTTP 404. The export link in these examples leads to a blank page.' },
  ...QC_PARTS.map(([id, title, description]) => ({ id, title, description })),
  { id: 'qc-sample-breakdown', title: 'Sample Breakdown',
    description: 'One row per sample with its quality figures and status, 25 to a page; the whole run, whatever sample is selected.' },
  { id: 'qc-charts', title: 'Processing charts',
    description: 'The four charts of the reads and bases processed, in a closed section that requests its data when first opened. Opened on load for the catalogue.' },
  { id: 'qc-help', title: 'QC help',
    description: 'The help card at the end of the page, of fixed text, and the control that opens the QC Help dialog.' },
  { id: 'taxonomy-page', title: 'Taxonomy page',
    description: 'The Taxonomy page of All Samples: its parts in order, for the Sankey and the Sunburst fixtures, with the settings the server applied (every fixture is drawn in the Classification chart group). The help is closed, as on opening the page. The unknown-sample entry is the server\'s answer HTTP 404. A setting changed in these examples asks for a chart the catalogue does not send, so the entry then shows the failed request.' },
  ...TAXONOMY_PARTS.map(([id, title, description]) => ({ id, title, description })),
  { id: 'validation-page', title: 'Validation page',
    description: 'The Validation page (Sequence Matching): its parts in order, for each response fixture; the two fixtures of one sample with that sample selected. The three Advanced sections are closed, as on opening the page. The unknown-sample entry is the server\'s answer HTTP 404. The export links in these examples lead to a blank page.' },
  ...VALIDATION_PARTS.map(([id, title, description]) => ({ id, title, description })),
  { id: 'validation-reads', title: 'Per-read Detail',
    description: 'The per-read selector and the chosen result\'s detail from a request of its own (the confidence call, three histograms, the reference subjects, one page of reads), in a closed Advanced section that requests the detail when first opened. Opened on load for the catalogue, for each per-read fixture with a validation fixture that holds its result. In these examples the reads export leads to a blank page.' },
  { id: 'validation-coverage', title: 'Genome Coverage sub-tab',
    description: 'The Validation page with the Genome Coverage sub-tab chosen (?tab=coverage in the URL), for each response fixture: the summary of the coverage checks (or the state the API describes), the result choice, the confidence filter and depth threshold with Apply, Export Report, the chosen result\'s plots and statistics, and the coverage cards, at most 30 until Show all. The first result is chosen when the URL names none; its plots are drawn from fixture validation_coverage_detail.whole_genome (batch: .batch) where that fixture holds it. A number changed and applied asks for plots the catalogue does not send. The export links in these examples lead to a blank page.' },
  { id: 'validation-coverage-detail', title: 'Coverage plots and statistics',
    description: 'One coverage result\'s plots and statistics from a request of its own: the statistics, the interpretation and the caveat as the API words them, the depth plot with the stretches below the threshold and the threshold line, the cumulative curve and the depth histogram; or the API\'s sentence when there is nothing to draw. Drawn for each detail fixture with the result of the coverage fixture that holds it. In the interface it is drawn under the result choice for the chosen result only.' },
  { id: 'validation-consensus', title: 'Consensus sub-tab',
    description: 'The Validation page with the Consensus sub-tab chosen (?tab=consensus in the URL), for each response fixture: the result choice, the chosen result\'s statistics with its badges, and Download FASTA when its file is on disk; or the state the API describes. The API\'s default result is shown when the URL names none. The FASTA links in these examples lead to a blank page.' },
  { id: 'validation-help', title: 'Validation help',
    description: 'The help card at the end of the page, of fixed text.' },
  { id: 'plotly-figures', title: 'Figures drawn by plotly',
    description: 'Figures built in Python and drawn in the browser by plotly.js, which is loaded when the first such figure is drawn. The backgrounds are made transparent and the layout\'s font takes the theme\'s text colour; nothing else of the figure is changed. The figures arrive as the API sends them, in which the Sankey\'s node labels set no colour of their own, so they take the theme\'s text colour in both themes.' },
]

type FixtureGroup = keyof typeof index

const words = (name: string) => name.replace(/_/g, ' ')

const fromFixture = (group: FixtureGroup, name: string) => `Fixture ${group}.${name}`
// The titles of the three states, distinct from any fixture's title.
const TITLE = {
  loading: 'request not answered (loading)',
  stale: 'connection lost, answer held (stale)',
  error: 'request failed, no data (error)',
  empty: 'nothing to show (empty)',
}
const LOADING_SOURCE = 'State: loading. The request has not been answered.'
const ERROR_SOURCE = 'State: error. The first request failed and there is no data.'
const emptySource = (group: FixtureGroup, name: string) =>
  `State: empty. Fixture ${group}.${name}: nothing for this component to show.`
const staleSource = (group: FixtureGroup, name: string) =>
  `State: stale. The connection is lost; the answer of fixture ${group}.${name} is held.`

const READINESS_CAPTION = 'The panel below the badge is shown as it reads when the badge is opened; '
  + 'in the interface it opens over the page.'

/** A component that shows one query, with the views of its fixture group. */
interface DataComponent<G extends FixtureGroup> {
  id: string
  title: string
  fixtures: G
  queryKey: QueryKey
  width: Width
  /** The fixture held in the stale entry. */
  staleFixture: string
  /** The fixture of the empty entry, for a component that has an empty state. */
  emptyFixture?: string
  /** The fixtures that have an entry; all of the group when not set. */
  only?: readonly string[]
  /** Other answers in the cache of every entry but the loading one (a second query the component reads). */
  extra?: [QueryKey, unknown][]
  /** The answer as the catalogue holds it (a copy of the fixture, changed where an example must differ). */
  hold?: (body: BodyOf<G>) => BodyOf<G>
  /** The entry's content; `body` is the answer in the cache, when there is one. */
  view: (body: BodyOf<G> | undefined) => ReactNode
  caption?: (body: BodyOf<G> | undefined) => string | undefined
}

/** The states every data component has an entry for, besides its fixtures. */
export const STATES = ['loading', 'stale', 'error'] as const

/**
 * The id of a fixture's entry: `<component>/<fixture>`, or
 * `<component>/fixture.<fixture>` for a fixture named like one of STATES
 * (run_status has a fixture named "error", a pipeline error, which is not the
 * failed request of `header/error`).
 */
export function fixtureId(component: string, name: string): string {
  return (STATES as readonly string[]).includes(name) ? `${component}/fixture.${name}` : `${component}/${name}`
}

function entry(c: { id: string; title: string; width: Width }, state: string, title: string, source: string,
  setup: Setup, content: ReactNode, caption?: string): Entry {
  return {
    id: `${c.id}/${state}`,
    group: c.id,
    title: `${c.title}: ${title}`,
    source,
    connection: setup.connection ?? 'live',
    caption,
    width: c.width,
    render: () => <Fixed setup={setup}>{content}</Fixed>,
  }
}

function dataEntries<G extends FixtureGroup>(c: DataComponent<G>): Entry[] {
  const extra = c.extra ?? []
  const hold = (name: string) => (c.hold ?? ((b: BodyOf<G>) => b))(fixture(c.fixtures, name))
  const out = index[c.fixtures].filter((name) => c.only === undefined || c.only.includes(name)).map((name) => {
    const body = hold(name)
    return entry(c, fixtureId(c.id, name).slice(c.id.length + 1), words(name), fromFixture(c.fixtures, name),
      { answers: [[c.queryKey, body], ...extra] }, c.view(body), c.caption?.(body))
  })
  const held = hold(c.staleFixture)
  out.push(entry(c, 'loading', TITLE.loading, LOADING_SOURCE, { pending: true }, c.view(undefined), c.caption?.(undefined)))
  if (c.emptyFixture !== undefined) {
    const none = hold(c.emptyFixture)
    out.push(entry(c, 'empty', TITLE.empty, emptySource(c.fixtures, c.emptyFixture),
      { answers: [[c.queryKey, none], ...extra] }, c.view(none), c.caption?.(none)))
  }
  out.push(
    entry(c, 'stale', TITLE.stale, staleSource(c.fixtures, c.staleFixture),
      { answers: [[c.queryKey, held], ...extra], connection: 'lost' }, c.view(held), c.caption?.(held)),
    entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[c.queryKey, serverError(c.queryKey)]], answers: extra },
      c.view(undefined), c.caption?.(undefined)),
  )
  return out
}

function serverError(queryKey: QueryKey): ApiError {
  return new ApiError(503, `GET ${queryKey.join('/')} answered HTTP 503 (catalogue)`)
}

// --- Dashboard ------------------------------------------------------------

const content = (node: ReactNode) => <div className="nm-dashboard">{node}</div>
const bar = (node: ReactNode) => <div className="nm-banner">{node}</div>
const topbar = (node: ReactNode) => <div className="nm-banner"><div className="nm-topbar">{node}</div></div>

const verdictBanner: DataComponent<'verdict'> = {
  id: 'verdict-banner', title: 'Verdict banner', fixtures: 'verdict', queryKey: keys.verdict, width: 'content',
  staleFixture: 'action_required', view: () => content(<DashboardVerdict />),
}

const alertPanel: DataComponent<'alerts'> = {
  id: 'alert-panel', title: 'Alert panel', fixtures: 'alerts', queryKey: keys.alerts, width: 'content',
  staleFixture: 'mixed_tiers', view: () => content(<DashboardAlerts />),
  caption: (body) => (body !== undefined && body.panel.cards.length === 0 && body.panel.error === null
    ? 'In this state the alert panel shows nothing at all, so the frame below is empty. An empty panel is not '
      + 'presented as a negative result: the verdict banner states why there is nothing to show.'
    : undefined),
}

const sampleList: DataComponent<'samples'> = {
  id: 'sample-list', title: 'Sample list', fixtures: 'samples', queryKey: keys.samples, width: 'content',
  staleFixture: 'two', view: () => content(<DashboardSamples />),
}

// --- Shell ----------------------------------------------------------------

const verdictStrip: DataComponent<'verdict'> = {
  id: 'verdict-strip', title: 'Verdict strip', fixtures: 'verdict', queryKey: keys.verdict, width: 'bar',
  staleFixture: 'action_required', view: () => bar(<VerdictStrip />),
}

const header: DataComponent<'run_status'> = {
  id: 'header', title: 'Run state and details', fixtures: 'run_status', queryKey: keys.runStatus, width: 'bar',
  staleFixture: 'running_realtime',
  view: () => (
    <div className="nm-banner">
      <div className="nm-topbar"><RunStateBadge /></div>
      <HeaderStatus />
    </div>
  ),
}

const readiness: DataComponent<'readiness'> = {
  id: 'readiness-badge', title: 'Readiness badge and panel', fixtures: 'readiness', queryKey: keys.readiness,
  width: 'bar', staleFixture: 'critical_failure',
  view: (body) => (
    <div className="nm-banner">
      {/* At the right of the bar, as in the shell; the panel opens below its end. */}
      <div className="nm-topbar"><span className="nm-spacer" /><ReadinessBadge /></div>
      {body !== undefined ? <div className="nm-cat-dropdown"><ReadinessPanel r={body} /></div> : null}
    </div>
  ),
  caption: (body) => (body !== undefined ? READINESS_CAPTION : undefined),
}

const sampleSelect: DataComponent<'samples'> = {
  id: 'sample-select', title: 'Sample selector', fixtures: 'samples', queryKey: keys.samples, width: 'bar',
  staleFixture: 'two', view: () => topbar(<SampleSelect />),
}

// --- States set up for the catalogue ----------------------------------------

const noSamples: SamplesResponse = { epoch: fixture('samples', 'two').epoch, samples: [], server_time: fixture('samples', 'two').server_time }
const NO_SAMPLES_SOURCE = 'A SamplesResponse set up for the catalogue: samples is empty.'

function sampleExtras(): Entry[] {
  const two = fixture('samples', 'two')
  const absent = 'barcode99'
  return [
    entry(sampleList, 'no-samples', 'no samples', NO_SAMPLES_SOURCE, { answers: [[keys.samples, noSamples]] },
      sampleList.view(undefined)),
    entry(sampleList, 'two-selected', `two, ${two.samples[1].name} selected`,
      `${fromFixture('samples', 'two')}, with ?sample=${two.samples[1].name} in the URL`,
      { answers: [[keys.samples, two]], url: `/?sample=${two.samples[1].name}` }, sampleList.view(undefined)),
    entry(sampleSelect, 'no-samples', 'no samples', NO_SAMPLES_SOURCE, { answers: [[keys.samples, noSamples]] },
      sampleSelect.view(undefined)),
    entry(sampleSelect, 'not-in-folder', `two, ${absent} selected`,
      `${fromFixture('samples', 'two')}, with ?sample=${absent} in the URL, a sample the list does not hold`,
      { answers: [[keys.samples, two]], url: `/?sample=${absent}` }, sampleSelect.view(undefined)),
  ]
}

const noticeComponent = { id: 'connection-notice', title: 'Connection notice', width: 'bar' as const }

function noticeEntries(): Entry[] {
  const notice = bar(<ConnectionNotice />)
  return [
    entry(noticeComponent, 'live', 'live', 'The page receives events.', { connection: 'live' }, notice,
      'While events arrive the notice shows nothing, so the frame below is empty; only an empty status region '
      + 'is present, so that a later change of state is announced.'),
    entry(noticeComponent, 'polling', 'polling', 'The page has no stream and the server answers.',
      { connection: 'polling' }, notice),
    entry(noticeComponent, 'lost', 'lost', 'The server does not answer; the notice gives the time of the last contact with it.',
      { connection: 'lost' }, notice),
    entry(noticeComponent, 'lost-before-data', 'lost before any data',
      'The server does not answer, and there has been no contact with it yet.', { connection: 'lost', lastContact: null }, notice),
  ]
}

// The first card of capped_129 as the only card of the panel, and the full
// list of its samples: the card's own samples first, then the rest of
// sample_count, read counts falling as in the fixture, the last a negative
// control.
const capped = fixture('alerts', 'capped_129')
const firstCard = capped.panel.cards[0]
const oneCard: AlertsResponse = {
  ...capped,
  panel: {
    ...capped.panel,
    cards: [firstCard],
    total: 1,
    critical_count: firstCard.tier === 'critical' ? 1 : 0,
    high_count: firstCard.tier === 'high' ? 1 : 0,
    watched_count: firstCard.tier === 'watched' ? 1 : 0,
    overflow_count: 0,
    overflow_names: [],
    error: null,
  },
}
// Without an attribution key the card states a count instead of "+N more",
// and these entries then show that (0 is never a key the panel sends).
const attributionTaxid = firstCard.attribution_taxid ?? 0

function allSamplesOf(): AlertSamplesResponse {
  const rest = Array.from({ length: firstCard.sample_count - firstCard.samples.length }, (_, j) => {
    const i = firstCard.samples.length + j
    const name = `barcode${String(i + 1).padStart(2, '0')}`
    return {
      sample: name,
      display_name: name,
      reads: firstCard.samples[0].reads - 7 * i,
      abundance: Math.round((6.25 - 0.0066 * i) * 100) / 100,
      is_negative_control: i === firstCard.sample_count - 1,
    }
  })
  return { epoch: capped.epoch, taxid: attributionTaxid, samples: [...firstCard.samples, ...rest] }
}

const alertSamplesComponent = { id: 'alert-samples', title: 'Samples behind "+N more"', width: 'content' as const }
const listKey = keys.alertSamples(attributionTaxid)
const OPENED = 'Opened on load for the catalogue; in the interface the list opens when "+N more" is chosen.'

function alertSampleEntries(): Entry[] {
  const all = allSamplesOf()
  const panel: [QueryKey, unknown] = [keys.alerts, oneCard]
  const base = `${fromFixture('alerts', 'capped_129')} (first card)`
  const withList = `${base}, and an AlertSamplesResponse of ${all.samples.length} samples set up for the catalogue`
  const opened = content(<OpenOnMount><DashboardAlerts /></OpenOnMount>)
  return [
    entry(alertSamplesComponent, 'opened', 'opened', withList, { answers: [panel, [listKey, all]] }, opened, OPENED),
    entry(alertSamplesComponent, 'loading', TITLE.loading, `${base}. ${LOADING_SOURCE}`,
      { answers: [panel], pending: true }, opened, OPENED),
    entry(alertSamplesComponent, 'stale', TITLE.stale, `${withList}. State: stale. The connection is lost; both answers are held.`,
      { answers: [panel, [listKey, all]], connection: 'lost' }, opened,
      `${OPENED} With the connection lost the mark is at the top of the alert panel, not on the list.`),
    entry(alertSamplesComponent, 'refetch-failed', 'refetch failed',
      `${withList}. The connection is live; the list's last request failed and its earlier answer is held.`,
      { answers: [panel, [listKey, all]], failed: [[listKey, serverError(listKey)]] }, opened, OPENED),
    entry(alertSamplesComponent, 'error', TITLE.error, `${base}. ${ERROR_SOURCE}`,
      { answers: [panel], failed: [[listKey, serverError(listKey)]] }, opened, OPENED),
    entry(alertSamplesComponent, 'gone', 'no longer available',
      `${base}. The list's request was answered HTTP 404: the card is no longer in the server's panel.`,
      { answers: [panel], failed: [[listKey, new ApiError(404, 'GET answered HTTP 404 (catalogue)')]] }, opened, OPENED),
  ]
}

// --- Organisms ------------------------------------------------------------

const organismsPage: DataComponent<'organisms'> = {
  id: 'organisms-page', title: 'Organisms page', fixtures: 'organisms', queryKey: keys.organisms(undefined),
  width: 'content', staleFixture: 'all_samples', view: () => <OrganismsPageBody />,
}

/** The drawings of the page's components, by catalogue group id. */
const PARTS: Record<string, (w: Wiring) => ReactNode> = {
  'organisms-summary': ({ data, selected, stale }) => (
    <OrganismSummary view={data.view} mostAbundant={selected[0] ?? null} stale={stale} />
  ),
  'organisms-watched-banner': ({ data }) => <WatchedBanner banner={data.view.watched_banner} />,
  'organisms-export': ({ data, selected, values, stale }) => (
    <ExportMenu view={data.view} filters={data.filters} values={values} sample={null} selectedCount={selected.length}
      stale={stale} />
  ),
  'organisms-watched': ({ data, stale }) => <WatchedSection view={data.view} filters={data.filters} stale={stale} />,
  'organisms-top': ({ data, selected }) => <TopOrganisms view={data.view} filters={data.filters} selected={selected} />,
  'organisms-filters': ({ data }) => (data.view.state === 'ok' ? <OrganismFilters filters={data.filters} /> : null),
  'organisms-table': ({ data, selected }) => (data.view.state === 'ok' ? <OrganismTable rows={selected} view={data.view} /> : null),
}

const EMPTY_SOURCE = `Fixture organisms.no_results. State: empty. The view holds no rows.`

function organismEntries(): Entry[] {
  const key = keys.organisms(undefined)
  const all = fixture('organisms', 'all_samples')
  const none = fixture('organisms', 'no_results')
  const samples = fixture('samples', 'two')
  const unknown = new ApiError(404, 'GET /samples/nope/organisms answered HTTP 404 (catalogue)',
    'No sample named "nope" in the current results.')
  const out: Entry[] = [
    entry(organismsPage, 'empty', 'no results (empty)', EMPTY_SOURCE, { answers: [[key, none]] }, organismsPage.view(none)),
    entry(organismsPage, 'unknown-sample', 'unknown sample', 'State set up for the catalogue: the request was answered HTTP 404.',
      { failed: [[key, unknown]] }, organismsPage.view(undefined)),
  ]
  for (const [id, title] of ORGANISM_PARTS) {
    const c = { id, title, width: 'content' as const }
    const view = id === 'organisms-freshness' ? <FreshnessPart /> : <OrganismPart draw={PARTS[id]} />
    const both: [QueryKey, unknown][] = [[keys.samples, samples]]
    const held = (body: unknown): Setup => ({ answers: [[key, body], ...both] })
    out.push(
      entry(c, 'loading', TITLE.loading, `${LOADING_SOURCE} (the organisms response)`, { pending: true }, view),
      entry(c, 'empty', 'no results (empty)', EMPTY_SOURCE, held(none), view),
      entry(c, 'stale', TITLE.stale, staleSource('organisms', 'all_samples'), { ...held(all), connection: 'lost' }, view),
      entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[key, serverError(key)]] }, view),
    )
  }
  return out
}

// --- Dashboard remainder ----------------------------------------------------

// The run status the Dashboard's figures read beside their own response (the
// Run Time figure, the waiting banner's elapsed time and the server clock).
const RUN_ANSWER: [QueryKey, unknown] = [keys.runStatus, fixture('run_status', 'running_realtime')]
const DRAWS_NOTHING_WHILE_SHARED = 'It shares the figures\' request: while that request is unanswered or has failed it '
  + 'draws nothing, so the frame below is empty; the figures show the state.'

const tiles: DataComponent<'dashboard'> = {
  id: 'dashboard-tiles', title: 'Figures', fixtures: 'dashboard', queryKey: keys.dashboard(undefined), width: 'content',
  staleFixture: 'all_samples', emptyFixture: 'no_results', extra: [RUN_ANSWER], view: () => content(<DashboardTiles />),
}

const waiting: DataComponent<'dashboard'> = {
  id: 'waiting-banner', title: 'Waiting banner', fixtures: 'dashboard', queryKey: keys.dashboard(undefined),
  width: 'content', only: ['waiting_for_first_batch'], staleFixture: 'waiting_for_first_batch', emptyFixture: 'all_samples',
  extra: [RUN_ANSWER], view: () => content(<DashboardWaiting />),
  caption: (body) => (body === undefined ? DRAWS_NOTHING_WHILE_SHARED
    : body.view.waiting === null ? 'No batch is awaited, so the banner draws nothing and the frame below is empty.' : undefined),
}

const freshness: DataComponent<'dashboard'> = {
  id: 'freshness-badge', title: 'Time since the results changed', fixtures: 'dashboard', queryKey: keys.dashboard(undefined),
  width: 'content', only: ['all_samples'], staleFixture: 'all_samples', emptyFixture: 'no_results', extra: [RUN_ANSWER],
  view: () => content(<DashboardFreshness />),
  caption: (body) => (body === undefined ? DRAWS_NOTHING_WHILE_SHARED : undefined),
}

const runTime: DataComponent<'run_status'> = {
  id: 'run-time-tile', title: 'Run Time figure', fixtures: 'run_status', queryKey: keys.runStatus, width: 'content',
  only: ['running_realtime', 'running_batch', 'starting', 'stopped_operator', 'complete_with_skipped_tasks'],
  staleFixture: 'running_realtime', emptyFixture: 'standby',
  view: () => content(<div className="nm-tiles"><DashboardRunTime /></div>),
}

const sampleTable: DataComponent<'dashboard_samples'> = {
  id: 'sample-table', title: 'Sample table', fixtures: 'dashboard_samples', queryKey: keys.sampleTable, width: 'content',
  staleFixture: 'every_status', emptyFixture: 'no_results', view: () => content(<DashboardSampleTable />),
}

const noticeList: DataComponent<'notices'> = {
  id: 'notice-list', title: 'General alerts', fixtures: 'notices', queryKey: keys.notices, width: 'content',
  staleFixture: 'running_with_backlog', view: () => content(<DashboardNotices />),
}

/** Computed, with nothing to report: the list's empty state, set up from run_complete. */
function noticeExtras(): Entry[] {
  const base = fixture('notices', 'run_complete')
  const none: NoticesResponse = { ...base, count: 0, level: null, groups: [] }
  return [entry(noticeList, 'empty', TITLE.empty,
    `State: empty. ${fromFixture('notices', 'run_complete')}, set up for the catalogue with no notices.`,
    { answers: [[keys.notices, none]] }, noticeList.view(none))]
}

const helpComponent = { id: 'help-dialog', title: 'Help', width: 'content' as const }

function helpEntries(): Entry[] {
  return [entry(helpComponent, 'closed', 'the control', 'Fixed text; no request.', {}, content(<DashboardHelp />))]
}

// --- Shell: throughput ------------------------------------------------------

const throughput: DataComponent<'run_status'> = {
  id: 'throughput-tile', title: 'Throughput', fixtures: 'run_status', queryKey: keys.runStatus, width: 'bar',
  only: ['throughput_normal', 'throughput_stalled', 'running_realtime'],
  staleFixture: 'throughput_normal', emptyFixture: 'standby', view: () => topbar(<ShellThroughput />),
}

// --- Pathogen Report --------------------------------------------------------

const reportComponent = { id: 'pathogen-report', title: 'Pathogen Report', width: 'content' as const }
const REPORT_CAPTION = 'Drawn in the page; in the interface this is the content of a dialog that opens over the page.'

/** The opening a report fixture answers: the surface it was opened from, and a number. */
function reportOpening(name: string): { kind: ReportKind; key: number } {
  const body = fixture('pathogen_report', name)
  return { kind: body.opened_from as ReportKind, key: body.report.shown_taxid ?? index.pathogen_report.indexOf(name) + 1 }
}

function reportView(o: { kind: ReportKind; key: number }): ReactNode {
  return content(<PathogenReportBody opening={o} sample={undefined} />)
}

function reportEntries(): Entry[] {
  const key = (o: { kind: ReportKind; key: number }) => keys.report(o.kind, o.key, undefined)
  const out = index.pathogen_report.map((name) => {
    const o = reportOpening(name)
    return entry(reportComponent, fixtureId(reportComponent.id, name).slice(reportComponent.id.length + 1), words(name),
      fromFixture('pathogen_report', name), { answers: [[key(o), fixture('pathogen_report', name)]] }, reportView(o),
      REPORT_CAPTION)
  })
  const held = reportOpening('alert_one_sample')
  const gone = { kind: 'organism' as ReportKind, key: 9999 }
  const goneError = new ApiError(404, 'GET /organisms/9999/report answered HTTP 404 (catalogue)',
    'No organism with taxid 9999 is shown.')
  out.push(
    entry(reportComponent, 'loading', TITLE.loading, LOADING_SOURCE, { pending: true }, reportView(held), REPORT_CAPTION),
    entry(reportComponent, 'stale', TITLE.stale, staleSource('pathogen_report', 'alert_one_sample'),
      { answers: [[key(held), fixture('pathogen_report', 'alert_one_sample')]], connection: 'lost' }, reportView(held),
      REPORT_CAPTION),
    entry(reportComponent, 'error', TITLE.error, ERROR_SOURCE, { failed: [[key(held), serverError(key(held))]] },
      reportView(held), REPORT_CAPTION),
    entry(reportComponent, 'gone', 'no longer shown',
      'State set up for the catalogue: the request was answered HTTP 404, the view no longer shows that organism.',
      { failed: [[key(gone), goneError]] }, reportView(gone), REPORT_CAPTION),
  )
  return out
}

// --- Reports page -----------------------------------------------------------

/**
 * A copy of a Reports response whose report URLs are `about:blank`: an
 * example must not open, or embed, a report of the current run, and the
 * catalogue sends no request to the server.
 */
function withoutReportUrls(body: ReportsResponse): ReportsResponse {
  if (body.view === null) return body
  return {
    ...body,
    view: {
      ...body.view,
      pipeline_reports: body.view.pipeline_reports.map((r) => (r.url === null ? r : { ...r, url: 'about:blank' })),
    },
  }
}

const reportsPage: DataComponent<'reports'> = {
  id: 'reports-page', title: 'Reports page', fixtures: 'reports', queryKey: keys.reports, width: 'content',
  staleFixture: 'realtime_run', emptyFixture: 'no_results', hold: withoutReportUrls,
  view: () => <div className="nm-reports"><ReportsBody /></div>,
}

type ReportsView = NonNullable<ReportsResponse['view']>

/**
 * The drawings of the page's parts, by catalogue group id: the fixture each
 * holds when stale, the drawing, and whether the page draws the part for a
 * view (ReportsLoaded).
 */
const REPORTS_DRAW: Record<string, [string, (v: ReportsView) => ReactNode, (v: ReportsView) => boolean]> = {
  'reports-performance': ['realtime_run', (v) => (v.performance ? <PerformancePanel performance={v.performance} /> : null),
    (v) => Boolean(v.performance)],
  'reports-taxpasta': ['realtime_run', (v) => (v.taxpasta ? <TaxpastaPanel taxpasta={v.taxpasta} /> : null),
    (v) => Boolean(v.taxpasta)],
  'reports-assembly': ['realtime_run', (v) => <AssemblyPanel assembly={v.assembly} />, () => true],
  'reports-pipeline': ['batch_run', (v) => <PipelineReportsCard reports={v.pipeline_reports} note={v.pipeline_reports_note} />,
    () => true],
  'reports-multiqc': ['batch_run', (v) => <MultiqcEmbed reports={v.pipeline_reports} multiqcKey={v.multiqc_key} frameKey="catalogue" />,
    (v) => v.multiqc_key !== null],
}

function reportsPartEntries(): Entry[] {
  const none = withoutReportUrls(fixture('reports', 'no_results'))
  const out: Entry[] = []
  for (const [id, title] of REPORTS_PARTS) {
    const [staleName, draw, drawn] = REPORTS_DRAW[id]
    const c = { id, title, width: 'content' as const }
    const view = <ReportsPart draw={draw} />
    const drawsNothing = none.view === null || !drawn(none.view)
    out.push(
      entry(c, 'loading', TITLE.loading, `${LOADING_SOURCE} (the reports response)`, { pending: true }, view),
      entry(c, 'empty', TITLE.empty, emptySource('reports', 'no_results'), { answers: [[keys.reports, none]] }, view,
        drawsNothing ? 'The page does not draw this part for a view without it, so the frame below is empty.' : undefined),
      entry(c, 'stale', TITLE.stale, staleSource('reports', staleName),
        { answers: [[keys.reports, withoutReportUrls(fixture('reports', staleName))]], connection: 'lost' }, view),
      entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[keys.reports, serverError(keys.reports)]] }, view),
    )
  }
  return out
}

// --- Quality Control page ---------------------------------------------------

const qcContent = (node: ReactNode) => <div className="nm-qc-page">{node}</div>
const QC_TABLE: [QueryKey, unknown] = [keys.qcTable, fixture('qc_samples', 'every_status')]

const qcPage: DataComponent<'qc'> = {
  id: 'qc-page', title: 'Quality Control page', fixtures: 'qc', queryKey: keys.qc(undefined), width: 'content',
  staleFixture: 'all_samples', emptyFixture: 'no_results', extra: [QC_TABLE], view: () => <QcPagePart />,
}

type QcView = QcResponse['view']

/**
 * The drawings of the page's parts, by catalogue group id: the drawing, and
 * whether the page draws anything for a view (the guidance banner is not
 * drawn without guidance).
 */
const QC_DRAW: Record<string, [(v: QcView, serverNow: number | null) => ReactNode, (v: QcView) => boolean]> = {
  'qc-stage-strip': [(v, now) => <StageStrip stage={v.stage} serverNow={now} />, () => true],
  'qc-guidance': [(v) => <Guidance guidance={v.guidance} />, (v) => v.guidance.tone !== 'none'],
  'qc-cards': [(v) => (v.state === 'ok' ? <QualityCards view={v} />
    : <QcStateNotice state={v.state} title={v.title} message={v.message} />), () => true],
  'qc-technical': [(v) => <OpenOnMount><TechnicalStats lines={v.technical} /></OpenOnMount>, () => true],
}

function qcPartEntries(): Entry[] {
  const key = keys.qc(undefined)
  const all = fixture('qc', 'all_samples')
  const none = fixture('qc', 'no_results')
  const out: Entry[] = [
    entry(qcPage, 'unknown-sample', 'unknown sample', 'State set up for the catalogue: the request was answered HTTP 404.',
      { failed: [[key, new ApiError(404, 'GET /samples/nope/qc answered HTTP 404 (catalogue)',
        'No sample named "nope" in the current results.')]], answers: [QC_TABLE] }, qcPage.view(undefined)),
  ]
  for (const [id, title] of QC_PARTS) {
    const c = { id, title, width: 'content' as const }
    let view: ReactNode
    let emptyCaption: string | undefined
    if (id === 'qc-export') {
      view = <QcExportPart />
    } else {
      const [draw, drawn] = QC_DRAW[id]
      view = <QcPart draw={draw} />
      emptyCaption = drawn(none.view) ? undefined
        : 'The page does not draw this part for a view without it, so the frame below is empty.'
    }
    out.push(
      entry(c, 'loading', TITLE.loading, `${LOADING_SOURCE} (the quality control response)`, { pending: true }, view),
      entry(c, 'empty', TITLE.empty, emptySource('qc', 'no_results'), { answers: [[key, none]] }, view, emptyCaption),
      entry(c, 'stale', TITLE.stale, staleSource('qc', 'all_samples'), { answers: [[key, all]], connection: 'lost' }, view),
      entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[key, serverError(key)]] }, view),
    )
  }
  return out
}

const qcSampleBreakdown: DataComponent<'qc_samples'> = {
  id: 'qc-sample-breakdown', title: 'Sample Breakdown', fixtures: 'qc_samples', queryKey: keys.qcTable, width: 'content',
  // The fixture named "empty" is the empty state's entry, not one of its own.
  staleFixture: 'every_status', emptyFixture: 'empty', only: index.qc_samples.filter((n) => n !== 'empty'),
  view: () => qcContent(<QcSampleBreakdown />),
}

const qcCharts: DataComponent<'qc_charts'> = {
  id: 'qc-charts', title: 'Processing charts', fixtures: 'qc_charts', queryKey: keys.qcCharts, width: 'content',
  staleFixture: 'seqkit', emptyFixture: 'empty', only: index.qc_charts.filter((n) => n !== 'empty'),
  // Without Export Plots: a PNG of example data would carry no example mark.
  view: () => qcContent(<OpenOnMount><QcCharts exportPlots={false} /></OpenOnMount>),
}

const qcHelpComponent = { id: 'qc-help', title: 'QC help', width: 'content' as const }

function qcHelpEntries(): Entry[] {
  return [entry(qcHelpComponent, 'closed', 'the card and its control', 'Fixed text; no request.', {}, qcContent(<QcHelp />))]
}

// --- Taxonomy page ----------------------------------------------------------

const TAXONOMY_KEY = keys.taxonomy(undefined, '')

const taxonomyPage: DataComponent<'taxonomy'> = {
  id: 'taxonomy-page', title: 'Taxonomy page', fixtures: 'taxonomy', queryKey: TAXONOMY_KEY, width: 'content',
  staleFixture: 'sankey', emptyFixture: 'filtered_to_nothing', only: ['sankey', 'sunburst'],
  view: () => <TaxonomyPagePart />,
}

// Every fixture is drawn by the chart, which shows each view state; the page
// and its controls are drawn for two (each holds labels whose look-up jsdom
// makes across the whole catalogue, so fewer copies keep its tests fast).
const taxonomyChart: DataComponent<'taxonomy'> = {
  id: 'taxonomy-chart', title: 'Classification chart', fixtures: 'taxonomy', queryKey: TAXONOMY_KEY, width: 'content',
  staleFixture: 'sankey', emptyFixture: 'filtered_to_nothing',
  view: () => <TaxonomyPart draw={(v) => <TaxonomyChart view={v} updating={false} />} />,
}

type TaxonomyView = TaxonomyResponse['view']

function taxonomyPartEntries(): Entry[] {
  const sankey = fixture('taxonomy', 'sankey')
  const none = fixture('taxonomy', 'filtered_to_nothing')
  const out: Entry[] = [
    entry(taxonomyPage, 'unknown-sample', 'unknown sample', 'State set up for the catalogue: the request was answered HTTP 404.',
      { failed: [[TAXONOMY_KEY, new ApiError(404, 'GET /samples/nope/taxonomy answered HTTP 404 (catalogue)',
        'No sample named "nope" in the current results.')]] }, taxonomyPage.view(undefined)),
  ]
  for (const [id, title] of TAXONOMY_PARTS) {
    const c = { id, title, width: 'content' as const }
    if (id === 'taxonomy-help') {
      out.push(
        entry(c, 'closed', 'closed, as on opening the page', 'Fixed text; no request.', {}, <HelpPart view="sankey" />),
        entry(c, 'sankey', 'opened, for the Sankey', 'Fixed text; no request.', {},
          <OpenOnMount><HelpPart view="sankey" /></OpenOnMount>),
        entry(c, 'sunburst', 'opened, for the Sunburst', 'Fixed text; no request.', {},
          <OpenOnMount><HelpPart view="sunburst" /></OpenOnMount>),
      )
      continue
    }
    if (id === 'taxonomy-chart') continue          // taxonomyChart, a data component
    const view = <TaxonomyPart draw={(v: TaxonomyView) => <ControlsPart view={v} />} />
    out.push(
      entry(c, 'loading', TITLE.loading, `${LOADING_SOURCE} (the taxonomy response)`, { pending: true }, view),
      entry(c, 'empty', TITLE.empty, emptySource('taxonomy', 'filtered_to_nothing'), { answers: [[TAXONOMY_KEY, none]] }, view),
      entry(c, 'stale', TITLE.stale, staleSource('taxonomy', 'sankey'),
        { answers: [[TAXONOMY_KEY, sankey]], connection: 'lost' }, view),
      entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[TAXONOMY_KEY, serverError(TAXONOMY_KEY)]] }, view),
    )
  }
  const watched = fixture('taxonomy', 'watched')
  out.push(
    entry({ id: 'taxonomy-controls', title: 'Chart settings', width: 'content' }, 'advanced-open',
      'Advanced Settings opened', `${fromFixture('taxonomy', 'sankey')}; Advanced Settings opened on load for the catalogue.`,
      { answers: [[TAXONOMY_KEY, sankey]] }, <TaxonomyPart draw={(v) => <ControlsPart view={v} open />} />),
    entry({ id: 'taxonomy-chart', title: 'Classification chart', width: 'content' }, 'updating',
      'new settings requested (Updating)', `${fromFixture('taxonomy', 'watched')}, held while the chart of new settings is requested.`,
      { answers: [[TAXONOMY_KEY, watched]] }, <TaxonomyPart draw={(v) => <TaxonomyChart view={v} updating />} />),
  )
  return out
}

const plotlyComponent = { id: 'plotly-figures', title: 'Figures drawn by plotly', width: 'content' as const }

function plotlyEntries(): Entry[] {
  return [entry(plotlyComponent, 'recorded', 'a Sankey and a Sunburst of an example tree',
    'Example data: figures recorded from the Taxonomy tab\'s Python builders on a small tree with one watched organism '
    + '(catalogue/taxonomy_figures.json), without title or annotations; no request.',
    {}, <RecordedTaxonomyFigures />,
    'The figures are example data recorded once from the Python builders; nothing in them comes from the current run.')]
}

// --- Validation page ----------------------------------------------------------

const VALIDATION_KEY = keys.validation(undefined, '')
type ValidationView = ValidationResponse['view']
const ignore = () => {}
const hasResults = (v: ValidationView) => v.state === 'ok' && v.blast_state === 'results'
const NOT_DRAWN = 'The page does not draw this part for a view without it, so the frame below is empty.'

// The fixtures of one sample are drawn with that sample selected (its own
// query key and the URL's sample); the others are All Samples.
const ALL_SAMPLES_VIEW = fixture('validation', 'populated').view.sample
const SAMPLE_FIXTURES = index.validation.filter((n) => fixture('validation', n).view.sample !== ALL_SAMPLES_VIEW)

const validationPage: DataComponent<'validation'> = {
  id: 'validation-page', title: 'Validation page', fixtures: 'validation', queryKey: VALIDATION_KEY, width: 'content',
  staleFixture: 'populated', emptyFixture: 'waiting', only: index.validation.filter((n) => !SAMPLE_FIXTURES.includes(n)),
  view: () => <ValidationPagePart />,
}

/** The drawings of the page's parts, by catalogue group id: the drawing, and whether the page draws it for a view. */
const VALIDATION_DRAW: Record<string, [(v: ValidationView, stale: Stale) => ReactNode, (v: ValidationView) => boolean]> = {
  'validation-banner': [(v) => <ValidationBanner view={v} />, () => true],
  'validation-batch': [(v) => (v.batch.available ? <BatchControls batch={v.batch} updating={false} onChange={ignore} /> : null),
    (v) => v.batch.available],
  'validation-summary': [(v) => <BlastSummary view={v} />, () => true],
  'validation-cards': [(v, stale) => (hasResults(v) ? <CardsPart view={v} stale={stale} /> : null), hasResults],
  'validation-chart': [(v) => (hasResults(v) ? (
    <OpenedSection title={VALIDATION_WORDS.matchTitle} intro={VALIDATION_WORDS.matchIntro}>
      {() => <MatchQualityChart view={v} />}
    </OpenedSection>) : null), hasResults],
  'validation-table': [(v) => (hasResults(v) ? (
    <OpenedSection title={VALIDATION_WORDS.tableTitle} intro={VALIDATION_WORDS.tableIntro}>
      {() => <BlastTable rows={v.rows} />}
    </OpenedSection>) : null), hasResults],
}

function validationPartEntries(): Entry[] {
  const populated = fixture('validation', 'populated')
  const none = fixture('validation', 'waiting')
  const unknownKey = keys.validation('nope', '')
  const out: Entry[] = [
    ...SAMPLE_FIXTURES.map((name) => {
      const body = fixture('validation', name)
      const sample = body.view.sample
      return entry(validationPage, name, words(name), `${fromFixture('validation', name)}, with ?sample=${sample} in the URL`,
        { answers: [[keys.validation(sample, ''), body]], url: `/?sample=${sample}` }, <ValidationPagePart />)
    }),
    entry(validationPage, 'unknown-sample', 'unknown sample',
      'State set up for the catalogue: the request was answered HTTP 404, with ?sample=nope in the URL.',
      { failed: [[unknownKey, new ApiError(404, 'GET /samples/nope/validation answered HTTP 404 (catalogue)',
        'No sample named "nope" in the current results.')]], url: '/?sample=nope' }, <ValidationPagePart />),
  ]
  for (const [id, title] of VALIDATION_PARTS) {
    const c = { id, title, width: 'content' as const }
    const [draw, drawn] = VALIDATION_DRAW[id]
    const view = <ValidationPart draw={draw} />
    out.push(
      entry(c, 'loading', TITLE.loading, `${LOADING_SOURCE} (the validation response)`, { pending: true }, view),
      entry(c, 'empty', TITLE.empty, emptySource('validation', 'waiting'), { answers: [[VALIDATION_KEY, none]] }, view,
        drawn(none.view) ? undefined : NOT_DRAWN),
      entry(c, 'stale', TITLE.stale, staleSource('validation', 'populated'),
        { answers: [[VALIDATION_KEY, populated]], connection: 'lost' }, view),
      entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[VALIDATION_KEY, serverError(VALIDATION_KEY)]] }, view),
    )
  }
  const batch = fixture('validation', 'batch')
  const failed = fixture('validation', 'failed')
  // The four results of populated, repeated to 35, each with a key of its own.
  const capped: ValidationResponse = {
    ...populated,
    view: {
      ...populated.view,
      rows: Array.from({ length: 35 }, (_, i) => ({ ...populated.view.rows[i % populated.view.rows.length], key: `catalogue-${i}` })),
    },
  }
  out.push(
    entry({ id: 'validation-batch', title: 'View choice', width: 'content' }, 'batch', 'a single batch shown',
      fromFixture('validation', 'batch'), { answers: [[VALIDATION_KEY, batch]] }, <ValidationPart draw={VALIDATION_DRAW['validation-batch'][0]} />),
    entry({ id: 'validation-cards', title: 'Result cards', width: 'content' }, 'failed-filter', 'filtered to Failed',
      `${fromFixture('validation', 'failed')}, with the filter set to Failed for the catalogue.`,
      { answers: [[VALIDATION_KEY, failed]] },
      <ValidationPart draw={(v, stale) => <CardsPart view={v} stale={stale} status="failed" />} />),
    entry({ id: 'validation-cards', title: 'Result cards', width: 'content' }, 'capped', 'more than 30 results (Show all)',
      `${fromFixture('validation', 'populated')}, set up for the catalogue with its four results repeated to 35.`,
      { answers: [[VALIDATION_KEY, capped]] }, <ValidationPart draw={VALIDATION_DRAW['validation-cards'][0]} />),
  )
  return out
}

const readsComponent = { id: 'validation-reads', title: 'Per-read Detail', width: 'content' as const }

/** The validation fixture holding a per-read fixture's result (populated first), and that result. */
function readsHolder(key: string): { name: string; body: ValidationResponse; row: ValidationView['rows'][number] } {
  for (const name of ['populated', ...index.validation]) {
    const body = fixture('validation', name)
    const row = body.view.rows.find((r) => r.key === key)
    if (row !== undefined) return { name, body, row }
  }
  throw new Error(`no validation fixture holds the result ${key}`)
}

function readsKey(row: ValidationView['rows'][number], view: ValidationView): QueryKey {
  return keys.validationReads(row.sample_id, row.taxid, validationReadsQuery(appliedView(view.batch), 0))
}

const readsView = (key: string) => <ValidationPart draw={(v, stale) => <ReadsSection view={v} stale={stale} read={key} />} />

function readsEntries(): Entry[] {
  const out = index.validation_reads.map((name) => {
    const reads = fixture('validation_reads', name)
    const { name: holder, body, row } = readsHolder(reads.reads.key)
    return entry(readsComponent, fixtureId(readsComponent.id, name).slice(readsComponent.id.length + 1), words(name),
      `${fromFixture('validation_reads', name)}, with ${fromFixture('validation', holder)} holding its result`,
      { answers: [[VALIDATION_KEY, body], [readsKey(row, body.view), reads]] }, readsView(reads.reads.key))
  })
  const ok = fixture('validation_reads', 'ok')
  const none = fixture('validation_reads', 'no_reads')
  const held = readsHolder(ok.reads.key)
  const empty = readsHolder(none.reads.key)
  const page: [QueryKey, unknown] = [VALIDATION_KEY, held.body]
  out.push(
    entry(readsComponent, 'loading', TITLE.loading, `${fromFixture('validation', held.name)}. ${LOADING_SOURCE} (the per-read response)`,
      { answers: [page], pending: true }, readsView(ok.reads.key)),
    entry(readsComponent, 'empty', TITLE.empty, emptySource('validation_reads', 'no_reads'),
      { answers: [[VALIDATION_KEY, empty.body], [readsKey(empty.row, empty.body.view), none]] }, readsView(none.reads.key)),
    entry(readsComponent, 'stale', TITLE.stale, staleSource('validation_reads', 'ok'),
      { answers: [page, [readsKey(held.row, held.body.view), ok]], connection: 'lost' }, readsView(ok.reads.key)),
    entry(readsComponent, 'error', TITLE.error, `${fromFixture('validation', held.name)}. ${ERROR_SOURCE}`,
      { answers: [page], failed: [[readsKey(held.row, held.body.view), serverError(readsKey(held.row, held.body.view))]] },
      readsView(ok.reads.key)),
  )
  return out
}

// --- Genome Coverage and Consensus sub-tabs ---------------------------------

type CoverageSection = ValidationCoverageResponse['section']
const coverageComponent = { id: 'validation-coverage', title: 'Genome Coverage sub-tab', width: 'content' as const }
const coverageDetailComponent = { id: 'validation-coverage-detail', title: 'Coverage plots and statistics', width: 'content' as const }
const consensusComponent = { id: 'validation-consensus', title: 'Consensus sub-tab', width: 'content' as const }

/** The selection of a section or consensus fixture: its sample, or undefined for All Samples. */
const selectionOf = (sample: string) => (sample === ALL_SAMPLES_VIEW ? undefined : sample)

/** The URL of the page with `tab` chosen, the fixture's sample and view, and `extra` parameters. */
function tabUrl(tab: string, sample: string | undefined, view: string, extra = ''): string {
  const params = new URLSearchParams(view)
  params.set('tab', tab)
  if (sample !== undefined) params.set('sample', sample)
  return `/?${params.toString()}${extra}`
}

/** The detail fixture of a coverage result in a view, if one holds it (batch for the single-batch view). */
function detailFixtureFor(key: string | undefined, body: ValidationCoverageResponse): string | undefined {
  if (key === undefined) return undefined
  const name = body.batch.mode === 'batch' ? 'batch' : 'whole_genome'
  return fixture('validation_coverage_detail', name).detail.key === key ? name : undefined
}

/** The page at ?tab=coverage holding `body`, with the first result's plots from its detail fixture when there is one. */
function coverageSetup(body: ValidationCoverageResponse, extra = ''): Setup {
  const sample = selectionOf(body.sample)
  const view = validationQuery(appliedView(body.batch))
  const answers: [QueryKey, unknown][] = [[keys.validationCoverage(sample, view), body]]
  const first = body.section.cards.find((c) => c.key === body.section.entries[0]?.key)
  const detail = detailFixtureFor(first?.key, body)
  if (first !== undefined && detail !== undefined) {
    answers.push([keys.validationCoverageDetail(first.sample_id, first.taxid, validationCoverageDetailQuery(appliedView(body.batch), {})),
      fixture('validation_coverage_detail', detail)])
  }
  return { answers, url: tabUrl('coverage', sample, view, extra) }
}

function coverageEntries(): Entry[] {
  const out = index.validation_coverage.map((name) => {
    const body = fixture('validation_coverage', name)
    const sample = selectionOf(body.sample)
    return entry(coverageComponent, fixtureId(coverageComponent.id, name).slice(coverageComponent.id.length + 1), words(name),
      `${fromFixture('validation_coverage', name)}${sample === undefined ? '' : `, with ?sample=${sample} in the URL`}`,
      coverageSetup(body), <ValidationPagePart />)
  })
  const populated = fixture('validation_coverage', 'populated')
  const allKey = keys.validationCoverage(undefined, '')
  const unknownKey = keys.validationCoverage('nope', '')
  // The six results of populated, repeated to 35, each with a key of its own.
  const cards: CoverageSection['cards'] = Array.from({ length: 35 }, (_, i) => ({
    ...populated.section.cards[i % populated.section.cards.length], key: `catalogue-${i}` }))
  const capped: ValidationCoverageResponse = {
    ...populated,
    section: { ...populated.section, cards, entries: cards.map((c) => ({ key: c.key, sample: c.sample_id, label: c.species })) },
  }
  out.push(
    entry(coverageComponent, 'loading', TITLE.loading, `${LOADING_SOURCE} (the coverage response)`,
      { pending: true, url: '/?tab=coverage' }, <ValidationPagePart />),
    entry(coverageComponent, 'empty', TITLE.empty, emptySource('validation_coverage', 'not_run'),
      coverageSetup(fixture('validation_coverage', 'not_run')), <ValidationPagePart />),
    entry(coverageComponent, 'stale', TITLE.stale, staleSource('validation_coverage', 'populated'),
      { ...coverageSetup(populated), connection: 'lost' }, <ValidationPagePart />),
    entry(coverageComponent, 'error', TITLE.error, ERROR_SOURCE,
      { failed: [[allKey, serverError(allKey)]], url: '/?tab=coverage' }, <ValidationPagePart />),
    entry(coverageComponent, 'unknown-sample', 'unknown sample',
      'State set up for the catalogue: the request was answered HTTP 404, with ?sample=nope in the URL.',
      { failed: [[unknownKey, new ApiError(404, 'GET /samples/nope/validation/coverage answered HTTP 404 (catalogue)',
        'No sample named "nope" in the current results.')]], url: '/?tab=coverage&sample=nope' }, <ValidationPagePart />),
    entry(coverageComponent, 'capped', 'more than 30 results (Show all)',
      `${fromFixture('validation_coverage', 'populated')}, set up for the catalogue with its six results repeated to 35; no result's plots are answered.`,
      { answers: [[allKey, capped]], url: '/?tab=coverage' }, <ValidationPagePart />),
    entry(coverageComponent, 'gone', 'the chosen result has left the view',
      `${fromFixture('validation_coverage', 'populated')}, with ?coverage=barcode99|1|minimap2 in the URL, a result the view does not hold.`,
      coverageSetup(populated, '&coverage=barcode99%7C1%7Cminimap2'), <ValidationPagePart />),
  )
  return out
}

/** The coverage fixture holding a detail fixture's result (batch for the single-batch view), and that result. */
function coverageHolder(name: string): { body: ValidationCoverageResponse; result: CoverageResult } {
  const body = fixture('validation_coverage', name === 'batch' ? 'batch' : 'populated')
  const key = fixture('validation_coverage_detail', name).detail.key
  const card = body.section.cards.find((c) => c.key === key)
  const label = body.section.entries.find((e) => e.key === key)?.label
  if (card === undefined || label === undefined) throw new Error(`no coverage fixture holds the result ${key}`)
  return { body, result: { resultKey: key, sample: card.sample_id, taxid: card.taxid, label } }
}

/** The detail query of a detail fixture: the holder's view and the filter and threshold it applied. */
function detailQueryOf(name: string, body: ValidationCoverageResponse): string {
  const d = fixture('validation_coverage_detail', name).detail
  return validationCoverageDetailQuery(appliedView(body.batch), { min_mapq: String(d.applied_min_mapq), depth: String(d.applied_depth) })
}

function coverageDetailEntries(): Entry[] {
  const keyOf = (name: string) => {
    const { body, result } = coverageHolder(name)
    return { result, query: detailQueryOf(name, body), key: keys.validationCoverageDetail(result.sample, result.taxid, detailQueryOf(name, body)) }
  }
  const out = index.validation_coverage_detail.map((name) => {
    const { result, query, key } = keyOf(name)
    const holder = name === 'batch' ? 'batch' : 'populated'
    return entry(coverageDetailComponent, fixtureId(coverageDetailComponent.id, name).slice(coverageDetailComponent.id.length + 1),
      words(name), `${fromFixture('validation_coverage_detail', name)}, the result of ${fromFixture('validation_coverage', holder)}`,
      { answers: [[key, fixture('validation_coverage_detail', name)]] }, <CoverageDetailPart result={result} query={query} />)
  })
  const ok = keyOf('whole_genome')
  const none = keyOf('no_paf')
  const deeper = validationCoverageDetailQuery({}, { min_mapq: '0', depth: '30' })
  out.push(
    entry(coverageDetailComponent, 'loading', TITLE.loading, `${LOADING_SOURCE} (the coverage detail response)`,
      { pending: true }, <CoverageDetailPart result={ok.result} query={ok.query} />),
    entry(coverageDetailComponent, 'empty', TITLE.empty, emptySource('validation_coverage_detail', 'no_paf'),
      { answers: [[none.key, fixture('validation_coverage_detail', 'no_paf')]] }, <CoverageDetailPart result={none.result} query={none.query} />),
    entry(coverageDetailComponent, 'stale', TITLE.stale, staleSource('validation_coverage_detail', 'whole_genome'),
      { answers: [[ok.key, fixture('validation_coverage_detail', 'whole_genome')]], connection: 'lost' },
      <CoverageDetailPart result={ok.result} query={ok.query} />),
    entry(coverageDetailComponent, 'error', TITLE.error, ERROR_SOURCE,
      { failed: [[ok.key, serverError(ok.key)]] }, <CoverageDetailPart result={ok.result} query={ok.query} />),
    entry(coverageDetailComponent, 'updating', 'another threshold requested (Updating)',
      `${fromFixture('validation_coverage_detail', 'whole_genome')}, held while a threshold of 30 is requested; the catalogue never answers that request.`,
      { answers: [[ok.key, fixture('validation_coverage_detail', 'whole_genome')]], pending: true },
      <UpdatingCoverageDetail result={ok.result} from={ok.query} to={deeper} />),
  )
  return out
}

/** The page at ?tab=consensus holding `body`. */
function consensusSetup(body: ValidationConsensusResponse, extra = ''): Setup {
  const sample = selectionOf(body.consensus.sample)
  return { answers: [[keys.validationConsensus(sample, ''), body]], url: tabUrl('consensus', sample, '', extra) }
}

function consensusEntries(): Entry[] {
  const out = index.validation_consensus.map((name) => {
    const body = fixture('validation_consensus', name)
    const sample = selectionOf(body.consensus.sample)
    return entry(consensusComponent, fixtureId(consensusComponent.id, name).slice(consensusComponent.id.length + 1), words(name),
      `${fromFixture('validation_consensus', name)}${sample === undefined ? '' : `, with ?sample=${sample} in the URL`}`,
      consensusSetup(body), <ValidationPagePart />)
  })
  const populated = fixture('validation_consensus', 'populated')
  const allKey = keys.validationConsensus(undefined, '')
  const unknownKey = keys.validationConsensus('nope', '')
  out.push(
    entry(consensusComponent, 'loading', TITLE.loading, `${LOADING_SOURCE} (the consensus response)`,
      { pending: true, url: '/?tab=consensus' }, <ValidationPagePart />),
    entry(consensusComponent, 'empty', TITLE.empty, emptySource('validation_consensus', 'not_generated'),
      consensusSetup(fixture('validation_consensus', 'not_generated')), <ValidationPagePart />),
    entry(consensusComponent, 'stale', TITLE.stale, staleSource('validation_consensus', 'populated'),
      { ...consensusSetup(populated), connection: 'lost' }, <ValidationPagePart />),
    entry(consensusComponent, 'error', TITLE.error, ERROR_SOURCE,
      { failed: [[allKey, serverError(allKey)]], url: '/?tab=consensus' }, <ValidationPagePart />),
    entry(consensusComponent, 'unknown-sample', 'unknown sample',
      'State set up for the catalogue: the request was answered HTTP 404, with ?sample=nope in the URL.',
      { failed: [[unknownKey, new ApiError(404, 'GET /samples/nope/validation/consensus answered HTTP 404 (catalogue)',
        'No sample named "nope" in the current results.')]], url: '/?tab=consensus&sample=nope' }, <ValidationPagePart />),
    entry(consensusComponent, 'gone', 'the chosen result has left the view',
      `${fromFixture('validation_consensus', 'populated')}, with ?consensus=barcode99|1 in the URL, a result the view does not hold.`,
      consensusSetup(populated, '&consensus=barcode99%7C1'), <ValidationPagePart />),
  )
  return out
}

const validationHelpComponent = { id: 'validation-help', title: 'Validation help', width: 'content' as const }

function validationHelpEntries(): Entry[] {
  return [entry(validationHelpComponent, 'closed', 'the card', 'Fixed text; no request.', {},
    <div className="nm-val-page"><ValidationHelp /></div>)]
}

const byGroup = (list: Entry[]) => groups.flatMap((g) => list.filter((e) => e.group === g.id))

export const entries: Entry[] = byGroup([
  ...dataEntries(verdictBanner),
  ...dataEntries(alertPanel),
  ...alertSampleEntries(),
  ...dataEntries(sampleList),
  ...dataEntries(waiting),
  ...dataEntries(freshness),
  ...helpEntries(),
  ...dataEntries(tiles),
  ...dataEntries(runTime),
  ...dataEntries(sampleTable),
  ...dataEntries(noticeList),
  ...noticeExtras(),
  ...dataEntries(throughput),
  ...dataEntries(verdictStrip),
  ...noticeEntries(),
  ...dataEntries(header),
  ...dataEntries(readiness),
  ...dataEntries(sampleSelect),
  ...sampleExtras(),
  ...dataEntries(organismsPage),
  ...organismEntries(),
  ...reportEntries(),
  ...dataEntries(reportsPage),
  ...reportsPartEntries(),
  ...dataEntries(qcPage),
  ...qcPartEntries(),
  ...dataEntries(qcSampleBreakdown),
  ...dataEntries(qcCharts),
  ...qcHelpEntries(),
  ...dataEntries(taxonomyPage),
  ...dataEntries(taxonomyChart),
  ...taxonomyPartEntries(),
  ...plotlyEntries(),
  ...dataEntries(validationPage),
  ...validationPartEntries(),
  ...readsEntries(),
  ...coverageEntries(),
  ...coverageDetailEntries(),
  ...consensusEntries(),
  ...validationHelpEntries(),
])
