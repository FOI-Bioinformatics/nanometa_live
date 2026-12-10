import './validation.css'

import { VisuallyHidden } from '@mantine/core'
import { Link, useNavigate, useRouterState, useSearch } from '@tanstack/react-router'
import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, validationQuery } from '../api/client'
import {
  useLastValidationCoverageOfSelection, useLastValidationOfSelection, useValidation, useValidationConsensus,
  useValidationCoverage,
} from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { validateValidationSearch, type ValidationSearch } from '../router'
import { useSelectedSample } from '../shell/useSelectedSample'
import { Advanced } from './Advanced'
import { BatchControls } from './BatchControls'
import { BlastCards } from './BlastCards'
import { API_EXPORTS, type ExportHrefs } from './cards'
import { BlastSummary } from './BlastSummary'
import { BlastTable } from './BlastTable'
import { ConsensusTab } from './ConsensusTab'
import { chosenTab } from './coverage'
import { CoverageTab } from './CoverageTab'
import { MatchQualityChart } from './MatchQualityChart'
import { ReadDetail } from './ReadDetail'
import { SubTabs, ValidationBanner, ValidationHeading } from './ValidationHeader'
import { ValidationHelp } from './ValidationHelp'
import { OWN_WORDS, WORDS } from './words'

export function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-val-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      {/* All Samples, in the default view. */}
      <Link to="/validation" search={{}}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

/** The URL keys that name one result of a selection (BLAST per-read, coverage, consensus). */
const RESULT_KEYS = ['read', 'coverage', 'consensus'] as const

type ResultKeys = Pick<ValidationSearch, (typeof RESULT_KEYS)[number]>

function resultKeys({ read, coverage, consensus }: ValidationSearch): ResultKeys {
  return { read, coverage, consensus }
}

/**
 * The page's search with the result keys of a previous sample dropped: the
 * sample selector keeps the rest of the URL, and a result of the previous
 * sample is not in the new sample's view, which then showed "The result
 * chosen is not in this view." in place of its own default. The keys stay
 * dropped (on screen at once, in the URL by a replacing navigation) until the
 * URL holds none of them, after which a choice under the new sample is kept.
 * A result that the new selection holds stays: one whose key names the new
 * sample (the link to one result, also when that result was already open), and
 * any result when All Samples is chosen (also by Back).
 */
function useSearchOfSample(sample: string | null, search: ValidationSearch): ValidationSearch {
  const navigate = useNavigate()
  const keys = resultKeys(search)
  const [last, setLast] = useState({ sample, keys })
  const dropped = last.sample === sample || sample === null ? [] : RESULT_KEYS.filter((name) =>
    keys[name] !== undefined && keys[name] === last.keys[name] && !keys[name].startsWith(`${sample}|`))
  const names = dropped.join(' ')
  if (names === '' && (last.sample !== sample || RESULT_KEYS.some((name) => keys[name] !== last.keys[name]))) setLast({ sample, keys })
  useEffect(() => {
    if (names === '') return
    void navigate({
      to: '.', replace: true,
      search: (prev: Record<string, unknown>) => ({ ...prev, ...without(names) }),
    } as never)
  }, [names, navigate])
  return names === '' ? search : { ...search, ...without(names) }
}

function without(names: string): ResultKeys {
  return Object.fromEntries(names.split(' ').map((name) => [name, undefined]))
}

/**
 * The result that a link from a finished validation leads to: its navigation
 * carries a `result` in the history state, by which the page opens the
 * closed per-read section (the Genome Coverage detail has none) and shows it
 * once its sub-tab is drawn. The same URL without it leaves the page as it is.
 */
function useLandedResult(drawn: boolean, show: () => void): void {
  const landed = useRouterState({ select: (s) => (s.location.state as { result?: string }).result })
  const [opened, setOpened] = useState<string>()
  if (landed !== undefined && landed !== opened) {
    setOpened(landed)
    show()
  }
  const scrolled = useRef<string>(undefined)
  useEffect(() => {
    if (!drawn || landed === undefined || scrolled.current === landed) return
    scrolled.current = landed
    document.querySelector('[data-val-part="coverage-detail"], [data-val-part="reads"]')?.scrollIntoView({ block: 'start' })
  }, [drawn, landed])
}

/** The 404 of a query that has no answer to show, else undefined. */
function notFound(query: { data: unknown; error: Error | null }): ApiError | undefined {
  return query.data === undefined && query.error instanceof ApiError && query.error.status === 404 ? query.error : undefined
}

/**
 * The Validation page's Sequence Matching (BLAST) part for the selected
 * sample (the root search parameter `sample`; absent means All Samples), in
 * the order of the current interface: the heading and introduction, the
 * scope banner, the view choice (when per-batch files exist), the sub-tabs,
 * the summary (or the state the API describes), the result cards, the three
 * closed "Advanced" sections (the match-quality chart, the results table
 * and the per-read detail, each drawn and requested only while open; their
 * open state lasts across samples and views; a link to one result opens the
 * per-read detail) and the help card. The view and batch in the URL are sent as their literal text
 * and the server states what it applied; the card filter and sort are
 * applied in the browser over the rows the API sent. Each selection and view
 * has its own query: a new sample starts from loading, and another view or
 * batch of the same sample keeps the previous view under an "Updating" mark
 * until it arrives. The page's sections without its visually hidden h1;
 * the exports lead to the API's routes unless `exportHrefs` says otherwise
 * (the catalogue's examples lead to a blank page). The URL parameter `tab`
 * chooses the Genome Coverage sub-tab (CoverageTab), which has its own query
 * of the same selection and view, or the Consensus sub-tab (ConsensusTab),
 * whose query is of the selection alone (the run so far, without the view
 * choice); each sub-tab's query is requested only while it is shown, and the
 * banner and the view controls come from the shown sub-tab's answer.
 */
export function ValidationPageBody({ exportHrefs = API_EXPORTS }: { exportHrefs?: ExportHrefs } = {}) {
  const [sample] = useSelectedSample()
  const search = useSearchOfSample(sample, validateValidationSearch(useSearch({ strict: false }) as Record<string, unknown>))
  const query = validationQuery({ view: search.view, batch: search.batch })
  const tab = chosenTab(search.tab)
  // Each sub-tab requests its own route only: the Genome Coverage response
  // carries the banner lines and the batch choice itself.
  const answer = useValidation(sample ?? undefined, query, tab === 'blast')
  const coverage = useValidationCoverage(sample ?? undefined, query, tab === 'coverage')
  // The consensus is the run so far in either view: the view alone is sent,
  // for the sentence that says so under the single-batch view.
  const consensus = useValidationConsensus(sample ?? undefined, validationQuery({ view: search.view }), tab === 'consensus')
  const navigate = useNavigate()
  const onChange = useCallback((patch: Partial<ValidationSearch>) => {
    void navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, ...patch }) } as never)
  }, [navigate])
  const last = useLastValidationOfSelection(sample ?? undefined)
  const lastCoverage = useLastValidationCoverageOfSelection(sample ?? undefined)
  const [open, setOpen] = useState({ chart: false, table: false, reads: false })
  const toggle = (part: keyof typeof open) => () => setOpen((o) => ({ ...o, [part]: !o[part] }))
  useLandedResult(tab === 'coverage' ? coverage.data !== undefined : answer.data !== undefined,
    () => setOpen((o) => ({ ...o, reads: true })))
  // A 404 of the request shown (no such sample) is the server's sentence.
  const unknownError = notFound(tab === 'coverage' ? coverage : tab === 'consensus' ? consensus : answer)
  const unknown = unknownError !== undefined
  // The banner lines and the view controls come from the sub-tab's answer
  // shown (the previous view of this selection while another is requested),
  // else from the last answer of that sub-tab held for this selection, so
  // that a view whose request failed still offers the way back.
  const held = tab === 'coverage'
    ? (coverage.data ?? (unknown ? undefined : lastCoverage))
    : tab === 'blast' ? (answer.data?.view ?? (unknown ? undefined : last?.view)) : undefined
  const updating = tab === 'coverage' ? coverage.isPlaceholderData : answer.isPlaceholderData
  // The Consensus sub-tab states the run so far: no view choice, and the
  // banner lines its own answer carries.
  const banner = tab === 'consensus' ? consensus.data?.consensus : held
  const scope = `${sample ?? ''}|${query}`
  return (
    <>
      <div data-val-part="heading"><ValidationHeading /></div>
      <div data-val-part="banner"><ValidationBanner view={banner} /></div>
      {held?.batch.available ? (
        <div data-val-part="view"><BatchControls batch={held.batch} updating={updating} onChange={onChange} /></div>
      ) : null}
      <div data-val-part="subtabs"><SubTabs tab={tab} /></div>
      {unknown ? (
        <UnknownSample detail={unknownError.detail} />
      ) : tab === 'consensus' ? (
        <QueryFrame query={consensus} errorText={OWN_WORDS.consensusError}>
          {(data, stale) => (
            <div className="nm-val-shown" data-val-part="consensus">
              <ConsensusTab data={data} search={search} onChange={onChange} stale={stale} fastaHref={exportHrefs.fasta} />
            </div>
          )}
        </QueryFrame>
      ) : tab === 'coverage' ? (
        <QueryFrame query={coverage} errorText={OWN_WORDS.coverageError}>
          {(data, stale) => (
            <div className="nm-val-shown" aria-busy={coverage.isPlaceholderData}>
              <CoverageTab
                data={data}
                search={search}
                onChange={onChange}
                sample={sample}
                stale={stale}
                updating={updating}
                scope={scope}
                exportHref={exportHrefs.coverage}
              />
            </div>
          )}
        </QueryFrame>
      ) : (
        <QueryFrame query={answer} errorText={OWN_WORDS.validationError}>
          {(data, stale) => (
            <div className="nm-val-shown" aria-busy={answer.isPlaceholderData}>
              <div data-val-part="summary"><BlastSummary view={data.view} /></div>
              {data.view.state === 'ok' && data.view.blast_state === 'results' ? (
                <div data-val-part="cards">
                  <BlastCards
                    view={data.view}
                    status={search.status}
                    sort={search.sort}
                    onChange={onChange}
                    sample={sample}
                    stale={stale}
                    updating={answer.isPlaceholderData}
                    scope={scope}
                    exportHref={exportHrefs.report}
                  />
                </div>
              ) : null}
              {data.view.state === 'ok' && data.view.blast_state === 'results' ? (
                <>
                  <div data-val-part="chart">
                    <Advanced title={WORDS.matchTitle} intro={WORDS.matchIntro} open={open.chart} onToggle={toggle('chart')}>
                      {() => <MatchQualityChart view={data.view} />}
                    </Advanced>
                  </div>
                  <div data-val-part="table">
                    <Advanced title={WORDS.tableTitle} intro={WORDS.tableIntro} open={open.table} onToggle={toggle('table')}>
                      {() => <BlastTable rows={data.view.rows} />}
                    </Advanced>
                  </div>
                  <div data-val-part="reads">
                    <Advanced title={WORDS.readsTitle} intro={WORDS.readsIntro} open={open.reads} onToggle={toggle('reads')}>
                      {() => (
                        <ReadDetail
                          view={data.view}
                          read={search.read}
                          onChoose={(key) => onChange({ read: key })}
                          stale={stale}
                          updating={answer.isPlaceholderData}
                          readsHref={exportHrefs.reads}
                        />
                      )}
                    </Advanced>
                  </div>
                </>
              ) : null}
            </div>
          )}
        </QueryFrame>
      )}
      <div data-val-part="help"><ValidationHelp /></div>
    </>
  )
}

/** The Validation page: its h1 and its sections. */
export function ValidationPage() {
  return (
    <div className="nm-val-page">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      <ValidationPageBody />
    </div>
  )
}
