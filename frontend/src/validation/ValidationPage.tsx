import './validation.css'

import { VisuallyHidden } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback, useState } from 'react'

import { ApiError, validationQuery } from '../api/client'
import { useLastValidationOfSelection, useValidation } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { validateValidationSearch, type ValidationSearch } from '../router'
import { useSelectedSample } from '../shell/useSelectedSample'
import { Advanced } from './Advanced'
import { BatchControls } from './BatchControls'
import { BlastCards } from './BlastCards'
import { API_EXPORTS, type ExportHrefs } from './cards'
import { BlastSummary } from './BlastSummary'
import { BlastTable } from './BlastTable'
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

/**
 * The Validation page's Sequence Matching (BLAST) part for the selected
 * sample (the root search parameter `sample`; absent means All Samples), in
 * the order of the current interface: the heading and introduction, the
 * scope banner, the view choice (when per-batch files exist), the sub-tabs,
 * the summary (or the state the API describes), the result cards, the three
 * closed "Advanced" sections (the match-quality chart, the results table
 * and the per-read detail, each drawn and requested only while open; their
 * open state lasts across samples and views) and the help card. The view and batch in the URL are sent as their literal text
 * and the server states what it applied; the card filter and sort are
 * applied in the browser over the rows the API sent. Each selection and view
 * has its own query: a new sample starts from loading, and another view or
 * batch of the same sample keeps the previous view under an "Updating" mark
 * until it arrives. The page's sections without its visually hidden h1;
 * the exports lead to the API's routes unless `exportHrefs` says otherwise
 * (the catalogue's examples lead to a blank page).
 */
export function ValidationPageBody({ exportHrefs = API_EXPORTS }: { exportHrefs?: ExportHrefs } = {}) {
  const [sample] = useSelectedSample()
  const search = validateValidationSearch(useSearch({ strict: false }) as Record<string, unknown>)
  const query = validationQuery({ view: search.view, batch: search.batch })
  const answer = useValidation(sample ?? undefined, query)
  const navigate = useNavigate()
  const onChange = useCallback((patch: Partial<ValidationSearch>) => {
    void navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, ...patch }) } as never)
  }, [navigate])
  const last = useLastValidationOfSelection(sample ?? undefined)
  const [open, setOpen] = useState({ chart: false, table: false, reads: false })
  const toggle = (part: keyof typeof open) => () => setOpen((o) => ({ ...o, [part]: !o[part] }))
  const error = answer.error
  const unknown = answer.data === undefined && error instanceof ApiError && error.status === 404
  // The banner lines and the view controls come from the answer shown (the
  // previous view of this selection while another is requested), else from
  // the last answer held for this selection, so that a view whose request
  // failed still offers the way back.
  const view = answer.data?.view ?? (unknown ? undefined : last?.view)
  const updating = answer.isPlaceholderData
  return (
    <>
      <div data-val-part="heading"><ValidationHeading /></div>
      <div data-val-part="banner"><ValidationBanner view={view} /></div>
      {view?.batch.available ? (
        <div data-val-part="view"><BatchControls batch={view.batch} updating={updating} onChange={onChange} /></div>
      ) : null}
      <div data-val-part="subtabs"><SubTabs /></div>
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <QueryFrame query={answer} errorText={OWN_WORDS.validationError}>
          {(data, stale) => (
            <div className="nm-val-shown" aria-busy={updating}>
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
                    updating={updating}
                    scope={`${sample ?? ''}|${query}`}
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
                          updating={updating}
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
