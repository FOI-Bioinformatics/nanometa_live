// The Validation page and each of its parts as catalogue entries: each part
// reads the page's own query (All Samples, the cumulative view) and is handed
// what the page hands it. The page is drawn without its visually hidden h1
// (the catalogue's own page owns the one h1), and its exports and the
// consensus FASTA lead to a blank page: an example must not download the
// current run's results.

import { useEffect, useRef, useState, type ReactNode } from 'react'

import type { ValidationResponse } from '../api/client'
import { useValidation } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { Advanced } from '../validation/Advanced'
import { BlastCards } from '../validation/BlastCards'
import { CoverageDetail } from '../validation/CoverageDetail'
import { ReadDetail } from '../validation/ReadDetail'
import type { ExportHrefs } from '../validation/cards'
import { ValidationPageBody } from '../validation/ValidationPage'
import { OWN_WORDS, WORDS } from '../validation/words'

type View = ValidationResponse['view']

/** Where the catalogue's export links lead. */
const BLANK_EXPORTS: ExportHrefs = {
  report: () => 'about:blank', reads: () => 'about:blank', coverage: () => 'about:blank', fasta: () => 'about:blank',
}

/** The page's sections in the page's frame. */
export function ValidationPagePart() {
  return <div className="nm-val-page"><ValidationPageBody exportHrefs={BLANK_EXPORTS} /></div>
}

/** One part of the page, in the states of the page's own query. */
export function ValidationPart({ draw }: { draw: (view: View, stale: Stale) => ReactNode }) {
  const query = useValidation(undefined, '')
  return (
    <div className="nm-val-page">
      <QueryFrame query={query} errorText={OWN_WORDS.validationError}>
        {(d, stale) => draw(d.view, stale)}
      </QueryFrame>
    </div>
  )
}

/** One of the page's Advanced sections, open on load (it can be closed). */
export function OpenedSection({ title, intro, children }: { title: string; intro: string; children: () => ReactNode }) {
  const [open, setOpen] = useState(true)
  return <Advanced title={title} intro={intro} open={open} onToggle={() => setOpen((o) => !o)}>{children}</Advanced>
}

/**
 * The result cards of a view, with their filter and sort kept in the entry
 * (the page keeps them in the URL): a change redraws the cards and sends
 * nothing. `status` is the filter shown first.
 */
export function CardsPart({ view, stale, status }: { view: View; stale: Stale; status?: string }) {
  const [choice, setChoice] = useState<{ status?: string; sort?: string }>({ status })
  return (
    <BlastCards
      view={view}
      status={choice.status}
      sort={choice.sort}
      onChange={(patch) => setChoice((c) => ({ ...c, ...patch }))}
      sample={null}
      stale={stale}
      updating={false}
      scope="catalogue"
      exportHref={BLANK_EXPORTS.report}
    />
  )
}

/** The per-read detail of the result `read` of a view, in its Advanced section opened on load. */
export function ReadsSection({ view, stale, read }: { view: View; stale: Stale; read: string }) {
  return (
    <OpenedSection title={WORDS.readsTitle} intro={WORDS.readsIntro}>
      {() => <ReadDetail view={view} read={read} onChoose={() => {}} stale={stale} updating={false} readsHref={BLANK_EXPORTS.reads} />}
    </OpenedSection>
  )
}

/** The result whose plots a coverage detail entry draws: its key, sample, taxid and label (from the section's card). */
export interface CoverageResult {
  resultKey: string
  sample: string
  taxid: number
  label: string
}

/**
 * One coverage result's plots and statistics, from the query `query` of the
 * entry's cache, under the result's label as a heading of the level the
 * page's section headings have (the plots' headings are one level below).
 */
export function CoverageDetailPart({ result, query }: { result: CoverageResult; query: string }) {
  const ref = useRef<HTMLDivElement>(null)
  return (
    <div className="nm-val-page">
      <h3 className="nm-val-section-title">{result.label}</h3>
      <CoverageDetail {...result} query={query} regionRef={ref} />
    </div>
  )
}

/**
 * The detail as it reads while another threshold of the same result is
 * requested: drawn first with `from` (an answer in the cache), then asked
 * for `to`, which the catalogue never answers, so the plots of `from` stay
 * under the Updating mark.
 */
export function UpdatingCoverageDetail({ result, from, to }: { result: CoverageResult; from: string; to: string }) {
  const [query, setQuery] = useState(from)
  // After the first drawing with `from`, as a threshold applied in the page would be.
  useEffect(() => {
    const t = setTimeout(() => setQuery(to), 0)
    return () => clearTimeout(t)
  }, [to])
  return <CoverageDetailPart result={result} query={query} />
}
