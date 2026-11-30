import '../components/Pager.css'
import '../components/table.css'

import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { validationReadsQuery, type ValidationReadsResponse, type ValidationResponse } from '../api/client'
import { useValidationReads } from '../api/queries'
import { BarChart } from '../charts/BarChart'
import { Count } from '../components/Count'
import { formatCount } from '../components/format'
import { PAGER_WORDS } from '../components/pagerWords'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { toneStyle, validationConfidenceStyle } from '../theme/tone'
import { appliedView, chosenRead, readOptions, readsExportHref } from './cards'
import { ExportLink } from './ExportLink'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationResponse['view']
type Row = View['rows'][number]
type Reads = ValidationReadsResponse['reads']

/** The level word (the API's), the score as Dash writes it and the reasons verbatim; never green or red. */
function Confidence({ reads }: { reads: Reads }) {
  const s = validationConfidenceStyle(reads.confidence_level)
  return (
    <section className="nm-val-confidence" data-confidence={reads.confidence_level} data-tone={s.tone}
      data-strength={s.strong ? 'strong' : 'plain'} style={{ borderColor: s.border }}>
      <p>
        <strong>{WORDS.confidenceLabel}</strong>
        <span className="nm-val-badge" data-confidence-level="" style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
          <s.Icon size={14} aria-hidden="true" />
          {reads.confidence_level_text}
        </span>
        {' '}
        <span className="nm-val-muted">{WORDS.confidenceScore(reads.confidence_score_text)}</span>
      </p>
      <ul>{reads.confidence_reasons.map((r) => <li key={r}>{r}</li>)}</ul>
    </section>
  )
}

/**
 * A bin's edges as text, with as many decimals as the bin's width needs to
 * tell neighbouring edges apart (at most 3): 400-520 for alignment lengths,
 * 90.95-91.25 for identities.
 */
function binLabel(edges: readonly number[], i: number): string {
  const width = edges[i + 1] - edges[i]
  const decimals = width > 0 ? Math.min(3, Math.max(0, Math.ceil(-Math.log10(width)) + 1)) : 1
  const f = new Intl.NumberFormat('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
  return `${f.format(edges[i])}-${f.format(edges[i + 1])}`
}

/** One histogram from the API's bins: a bar per bin, labelled by its edges. */
function Histogram({ histogram }: { histogram: Reads['histograms'][number] }) {
  const bars = histogram.counts.map((n, i) => ({ key: String(i), label: binLabel(histogram.edges, i), value: n }))
  return (
    <div className="nm-val-histogram" data-histogram={histogram.title}>
      <BarChart title={histogram.title} caption={histogram.title} yLabel={WORDS.histogramY} xLabel={histogram.x_label} bars={bars} />
      <span className="nm-val-xlabel">{histogram.x_label}</span>
    </div>
  )
}

function Subjects({ reads }: { reads: Reads }) {
  const id = useId()
  return (
    <div className="nm-val-subjects">
      <h4 id={id} className="nm-val-subheading">{WORDS.subjectsTitle}</h4>
      <div className="nm-st-scroll">
        <table className="nm-st-table" aria-labelledby={id}>
          <thead>
            <tr>
              <th scope="col">{WORDS.colSubject}</th>
              <th scope="col" data-numeric="">{WORDS.colReads}</th>
              <th scope="col" data-numeric="">{WORDS.colMeanIdentity}</th>
            </tr>
          </thead>
          <tbody>
            {reads.top_subjects.map((s) => (
              <tr key={s.sseqid}>
                <td>{s.sseqid}</td>
                <td data-numeric=""><Count value={s.reads} /></td>
                <td data-numeric="">{s.mean_pident_text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {reads.subjects_remainder ? <p className="nm-val-muted" data-subjects-remainder="">{reads.subjects_remainder}</p> : null}
    </div>
  )
}

/** One page of the reads, in the server's order (best bitscore first), and the way to the next. */
function ReadsTable({ reads, onOffset, updating }: { reads: Reads; onOffset: (offset: number) => void; updating: boolean }) {
  const id = useId()
  const { page } = reads
  const last = page.offset + page.rows.length
  return (
    <div className="nm-val-reads" aria-busy={updating}>
      <h4 id={id} className="nm-val-subheading">{WORDS.readsTableTitle}</h4>
      {reads.sampled_note ? <p className="nm-val-muted" data-sampled-note="">{reads.sampled_note}</p> : null}
      <div className="nm-st-scroll">
        <table className="nm-st-table" aria-labelledby={id}>
          <thead>
            <tr>
              <th scope="col">{WORDS.colRead}</th>
              <th scope="col">{WORDS.colBestHit}</th>
              <th scope="col" data-numeric="">{WORDS.colIdentity}</th>
              <th scope="col" data-numeric="">{WORDS.colLength}</th>
              <th scope="col" data-numeric="">{WORDS.colBitscore}</th>
              <th scope="col" data-numeric="">{WORDS.colEvalue}</th>
              <th scope="col" data-numeric="">{WORDS.colQcov}</th>
            </tr>
          </thead>
          <tbody>
            {page.rows.map((r, i) => (
              <tr key={`${page.offset + i}`}>
                <td>{r.qseqid}</td>
                <td>{r.sseqid}</td>
                <td data-numeric="">{r.pident_text}</td>
                <td data-numeric="">{r.length === null ? '--' : <Count value={r.length} />}</td>
                <td data-numeric="">{r.bitscore_text}</td>
                <td data-numeric="">{r.evalue_text}</td>
                <td data-numeric="">{r.qcovs_text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {page.total > page.limit ? (
        <div className="nm-pager nm-val-reads-pager">
          <button type="button" disabled={page.offset === 0} onClick={() => onOffset(Math.max(0, page.offset - page.limit))}>
            {PAGER_WORDS.previousPage}
          </button>
          <span>{OWN_WORDS.readsPage(page.rows.length === 0 ? 0 : page.offset + 1, last, formatCount(page.total))}</span>
          <button type="button" disabled={last >= page.total} onClick={() => onOffset(page.offset + page.limit)}>
            {PAGER_WORDS.nextPage}
          </button>
        </div>
      ) : null}
    </div>
  )
}

/** A detail without reads, or a file that could not be read: the API's sentence. */
function ReadsNotice({ reads }: { reads: Reads }) {
  const error = reads.state === 'error'
  const s = toneStyle(error ? 'caution' : 'neutral')
  const Icon = error ? IconAlertTriangle : IconInfoCircle
  return (
    <div className="nm-val-notice" data-reads-state={reads.state} data-tone={error ? 'caution' : 'neutral'}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <p role={error ? 'alert' : undefined}>{reads.message}</p>
    </div>
  )
}

function Detail({ row, view }: { row: Row; view: View }) {
  const [paging, setPaging] = useState<{ key: string; offset: number }>({ key: row.key, offset: 0 })
  const offset = paging.key === row.key ? paging.offset : 0
  const query = validationReadsQuery(appliedView(view.batch), offset)
  const answer = useValidationReads(row.sample_id, row.taxid, query, true)
  return (
    <QueryFrame query={answer} errorText={OWN_WORDS.readsError} staleMark="compact">
      {(data) => {
        const reads = data.reads
        return (
          <div className="nm-val-detail-body" data-reads-key={reads.key}>
            {reads.horizon_note ? <p className="nm-val-muted" data-horizon-note="">{reads.horizon_note}</p> : null}
            {reads.state !== 'ok' ? <ReadsNotice reads={reads} /> : (
              <>
                <Confidence reads={reads} />
                <div className="nm-val-histograms">
                  {reads.histograms.map((h) => <Histogram key={h.title} histogram={h} />)}
                </div>
                <Subjects reads={reads} />
                <ReadsTable reads={reads} updating={answer.isPlaceholderData}
                  onOffset={(o) => setPaging({ key: row.key, offset: o })} />
              </>
            )}
          </div>
        )
      }}
    </QueryFrame>
  )
}

export interface ReadDetailProps {
  view: View
  /** The URL's key of the chosen result; an unknown or absent key reads as the first entry. */
  read: string | undefined
  onChoose: (key: string) => void
  stale: Stale
  /** True while another view or batch replaces the one shown: the export is disabled. */
  updating: boolean
}

/**
 * The per-read detail: the selector of the BLAST results grouped by sample
 * under the headers the API sends (headers are not selectable, as in the
 * current interface), the first entry chosen by default; then the chosen
 * result's reads export (every read's best hit) and its detail from GET
 * .../reads (the confidence call, three histograms of the API's bins, the
 * reference subjects, one page of 50 reads with the way to the next). Mounted only while its section is
 * open, which is what requests the detail; an open detail follows every
 * event that refetches the page (V8).
 */
export function ReadDetail({ view, read, onChoose, stale, updating }: ReadDetailProps) {
  const selectId = useId()
  const options = readOptions(view)
  const row = chosenRead(options, read)
  const label = options.find((o) => o.kind === 'entry' && o.row.key === row?.key)?.label
  return (
    <div className="nm-val-detail-section">
      <div className="nm-val-controls">
        <div className="nm-val-field">
          <label htmlFor={selectId} className="nm-val-label">{WORDS.readsChoice}</label>
          <select id={selectId} className="nm-val-select" value={row?.key ?? ''} onChange={(e) => onChoose(e.currentTarget.value)}>
            {options.map((o) => (o.kind === 'header'
              ? <option key={`header:${o.sample}`} value={`header:${o.sample}`} disabled>{o.label}</option>
              : <option key={o.row.key} value={o.row.key}>{o.label}</option>))}
          </select>
        </div>
        {row === null ? null : (
          <ExportLink href={readsExportHref(row, view.batch)} label={WORDS.exportReads} stale={stale} updating={updating} subject={label} />
        )}
      </div>
      {row === null ? null : <Detail key={row.key} row={row} view={view} />}
    </div>
  )
}
