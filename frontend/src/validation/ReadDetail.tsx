import '../components/Pager.css'
import '../components/table.css'

import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { validationReadsQuery, type ValidationReadsResponse, type ValidationResponse } from '../api/client'
import { useValidationReads } from '../api/queries'
import { BarChart } from '../charts/BarChart'
import { NO_VALUE } from '../charts/text'
import { Count } from '../components/Count'
import { formatCount } from '../components/format'
import { PAGER_WORDS } from '../components/pagerWords'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { toneStyle, validationConfidenceStyle } from '../theme/tone'
import { appliedView, chosenRead, readSamples, readsExportHref, type ExportHrefs } from './cards'
import { ExportLink } from './ExportLink'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationResponse['view']
type Row = View['rows'][number]
type Reads = ValidationReadsResponse['reads']

/**
 * The level word (the API's), the score as Dash writes it, the reasons and the sentence on what the call weighs
 * (`confidence_help`), all verbatim; never green or red.
 */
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
      <p className="nm-val-muted" data-confidence-help="">{reads.confidence_help}</p>
    </section>
  )
}

/** One histogram from the API's bins: a bar per bin, labelled by the text the API sends for it. */
function Histogram({ histogram }: { histogram: Reads['histograms'][number] }) {
  const bars = histogram.counts.map((n, i) => ({ key: String(i), label: histogram.labels[i] ?? '', value: n }))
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
                <td data-numeric="">{r.length === null ? NO_VALUE : <Count value={r.length} />}</td>
                <td data-numeric="">{r.bitscore_text}</td>
                <td data-numeric="">{r.evalue_text}</td>
                <td data-numeric="">{r.qcovs_text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {/* Also past the end (the reads shrank under an open page), so an
          empty page keeps the way back. */}
      {page.total > page.limit || page.offset > 0 ? (
        <div className="nm-pager nm-val-reads-pager">
          <button type="button" disabled={page.offset === 0} onClick={() => onOffset(Math.max(0, page.offset - page.limit))}>
            {PAGER_WORDS.previousPage}
          </button>
          <span>{OWN_WORDS.readsPage(
            formatCount(page.rows.length === 0 ? 0 : page.offset + 1), formatCount(last), formatCount(page.total))}</span>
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
    <>
      <h4 className="nm-val-subheading" data-detail-heading="">{WORDS.readsHeading(row.species, row.sample_id)}</h4>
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
    </>
  )
}

export interface ReadDetailProps {
  view: View
  /** The URL's key of the chosen result; an absent key reads as the first entry, an unknown one as none (stated). */
  read: string | undefined
  onChoose: (key: string) => void
  stale: Stale
  /** True while another view or batch replaces the one shown: the export is disabled. */
  updating: boolean
  /** Where Export reads (TSV) leads; the API's TSV of the chosen result unless given. */
  readsHref?: ExportHrefs['reads']
}

/**
 * The per-read detail: the choice of a sample (its label as the API sends
 * it), then of one of that sample's BLAST results (ruling T9-a: two selects
 * in place of the current interface's one list grouped by sample, which
 * held an option per result of the run), the first sample's first entry
 * by default; the sample shown is the chosen result's, and choosing a
 * sample chooses its first entry. A chosen result that has left the view
 * is stated and nothing is shown in its place until the operator chooses.
 * Then the chosen result's reads export
 * (every read's best hit) and its detail from GET .../reads (the
 * confidence call, three histograms of the API's bins, the reference
 * subjects, one page of 50 reads with the way to the next). Mounted only
 * while its section is open, which is what requests the detail; an open
 * detail follows every event that refetches the page (V8).
 */
export function ReadDetail({ view, read, onChoose, stale, updating, readsHref = readsExportHref }: ReadDetailProps) {
  const sampleId = useId()
  const organismId = useId()
  const legendId = useId()
  const samples = readSamples(view)
  const { row, gone } = chosenRead(samples, read)
  const current = samples.find((s) => s.sample === row?.sample_id)
  const label = current?.entries.find((e) => e.row.key === row?.key)?.label
  return (
    <div className="nm-val-detail-section">
      <div className="nm-val-controls">
        <fieldset className="nm-val-fieldset nm-val-read-choice" aria-labelledby={legendId}>
          <legend id={legendId} className="nm-val-label">{WORDS.readsChoice}</legend>
          <div className="nm-val-field">
            <label htmlFor={sampleId} className="nm-val-label">{OWN_WORDS.readsSample}</label>
            <select id={sampleId} className="nm-val-select" value={current?.sample ?? ''}
              onChange={(e) => {
                const first = samples.find((s) => s.sample === e.currentTarget.value)?.entries[0]
                if (first !== undefined) onChoose(first.row.key)
              }}>
              {current === undefined ? <option value="" disabled>{WORDS.readsPlaceholder}</option> : null}
              {samples.map((s) => <option key={s.sample} value={s.sample}>{s.label}</option>)}
            </select>
          </div>
          <div className="nm-val-field">
            <label htmlFor={organismId} className="nm-val-label">{OWN_WORDS.readsOrganism}</label>
            <select id={organismId} className="nm-val-select" value={row?.key ?? ''} onChange={(e) => onChoose(e.currentTarget.value)}>
              {row === null ? <option value="" disabled>{WORDS.readsPlaceholder}</option> : null}
              {(current?.entries ?? []).map((e) => <option key={e.row.key} value={e.row.key}>{e.label}</option>)}
            </select>
          </div>
        </fieldset>
        {row === null ? null : (
          <ExportLink href={readsHref(row, view.batch)} label={WORDS.exportReads} stale={stale} updating={updating} subject={label} />
        )}
      </div>
      {gone ? <p className="nm-val-muted" role="status" data-read-gone="">{OWN_WORDS.resultGone}</p> : null}
      {row === null ? null : <Detail key={row.key} row={row} view={view} />}
    </div>
  )
}
