// The catalogue's entries: every component in every state, drawn from the
// response fixtures the Python suite writes (tests/fixtures/api/, listed in
// index.json) and, where an entry says so, from a state set up here. The
// entries are built from the index, so a fixture added later appears without
// an edit to this file.

import type { QueryKey } from '@tanstack/react-query'
import type { ReactNode } from 'react'

import { ApiError, type AlertSamplesResponse, type AlertsResponse, type SamplesResponse } from '../api/client'
import type { Connection } from '../api/connection'
import { keys } from '../api/queries'
import { DashboardAlerts } from '../dashboard/AlertPanel'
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

export const groups: Group[] = [
  { id: 'verdict-banner', title: 'Verdict banner',
    description: 'The verdict for all samples, in full, at the top of the Dashboard.' },
  { id: 'alert-panel', title: 'Alert panel',
    description: 'One card per watched organism above its alert threshold, on the Dashboard below the banner.' },
  { id: 'alert-samples', title: 'Samples behind "+N more"',
    description: 'The full sample list of one alert card, fetched when its "+N more" control is opened. Shown here with the first card of fixture alerts.capped_129 as the only card of the panel.' },
  { id: 'sample-list', title: 'Sample list',
    description: 'Every sample with its marks, on the Dashboard; choosing one sets the selected sample.' },
  { id: 'verdict-strip', title: 'Verdict strip',
    description: 'The verdict on one line, under the top bar on every page. Where it ends in an ellipsis, the full text is in its title (shown on hover) and in the banner.' },
  { id: 'connection-notice', title: 'Connection notice',
    description: 'How the page is kept current when it is not receiving events, directly above the verdict strip.' },
  { id: 'header', title: 'Run state and details',
    description: 'The run state badge and status in the top bar, and the details line under the verdict strip.' },
  { id: 'readiness-badge', title: 'Readiness badge and panel',
    description: 'The readiness badge in the top bar, and the panel it opens.' },
  { id: 'sample-select', title: 'Sample selector',
    description: 'The selected sample, in the top bar; the choice is kept in the URL.' },
]

type FixtureGroup = keyof typeof index

const words = (name: string) => name.replace(/_/g, ' ')

const fromFixture = (group: FixtureGroup, name: string) => `Fixture ${group}.${name}`
// The titles of the three states, distinct from any fixture's title.
const TITLE = {
  loading: 'request not answered (loading)',
  stale: 'connection lost, answer held (stale)',
  error: 'request failed, no data (error)',
}
const LOADING_SOURCE = 'State: loading. The request has not been answered.'
const ERROR_SOURCE = 'State: error. The first request failed and there is no data.'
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
  const out = index[c.fixtures].map((name) => {
    const body = fixture(c.fixtures, name)
    return entry(c, fixtureId(c.id, name).slice(c.id.length + 1), words(name), fromFixture(c.fixtures, name),
      { answers: [[c.queryKey, body]] }, c.view(body), c.caption?.(body))
  })
  const held = fixture(c.fixtures, c.staleFixture)
  out.push(
    entry(c, 'loading', TITLE.loading, LOADING_SOURCE, { pending: true }, c.view(undefined)),
    entry(c, 'stale', TITLE.stale, staleSource(c.fixtures, c.staleFixture),
      { answers: [[c.queryKey, held]], connection: 'lost' }, c.view(held), c.caption?.(held)),
    entry(c, 'error', TITLE.error, ERROR_SOURCE, { failed: [[c.queryKey, serverError(c.queryKey)]] }, c.view(undefined)),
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

const byGroup = (list: Entry[]) => groups.flatMap((g) => list.filter((e) => e.group === g.id))

export const entries: Entry[] = byGroup([
  ...dataEntries(verdictBanner),
  ...dataEntries(alertPanel),
  ...alertSampleEntries(),
  ...dataEntries(sampleList),
  ...dataEntries(verdictStrip),
  ...noticeEntries(),
  ...dataEntries(header),
  ...dataEntries(readiness),
  ...dataEntries(sampleSelect),
  ...sampleExtras(),
])
