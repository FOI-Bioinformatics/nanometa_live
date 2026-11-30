import { VisuallyHidden } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { useId, useMemo, useState } from 'react'

import type { ValidationResponse } from '../api/client'
import { staleWords } from '../components/format'
import type { Stale } from '../components/StateFrame'
import { validationStatusStyle } from '../theme/tone'
import { ALL, CARD_CAP, chosen, sortRows, validationExportHref } from './cards'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationResponse['view']
type Row = View['rows'][number]

/**
 * Export Report: a plain link to the export route of the view shown, so the
 * browser makes the request and the server names the file. While the view is
 * not current the link would download what the server holds now: it is then
 * disabled and carries the stale words, as the QC export is.
 */
function ExportLink({ href, stale }: { href: string; stale: Stale }) {
  const reasonId = useId()
  if (stale !== null) {
    const reason = staleWords(stale.receivedAt)
    return (
      <div className="nm-val-export">
        <button type="button" className="nm-val-export-off" aria-disabled="true" aria-describedby={reasonId} title={reason}>
          <IconDownload size={16} aria-hidden="true" />
          {WORDS.exportReport}
        </button>
        <VisuallyHidden id={reasonId}>{reason}</VisuallyHidden>
      </div>
    )
  }
  return (
    <div className="nm-val-export">
      <a href={href} download>
        <IconDownload size={16} aria-hidden="true" />
        {WORDS.exportReport}
      </a>
    </div>
  )
}

function Figure({ label, value, note, hint, noteColor }: {
  label: string
  value: string
  note?: string
  hint?: string
  noteColor?: string
}) {
  return (
    <div className="nm-val-figure">
      <small className="nm-val-muted">{label}</small>
      <strong className="nm-val-figure-value">{value}</strong>
      {note === undefined ? null : <small style={{ color: noteColor }}>{note}</small>}
      {hint === undefined ? null : <small className="nm-val-muted">{hint}</small>}
    </div>
  )
}

/**
 * One BLAST result: the species with the status icon and badge word, the
 * explanation, the reads validated (count and share), the mean identity and
 * the read alignment, the detail line when the API sends one, a bar of the
 * share validated when it was measured, and the sample. Colour follows
 * ruling 4: Confirmed neutral and strong, Partial, Low Confidence and
 * Failed amber, No Data neutral; never green or red.
 */
function ResultCard({ row }: { row: Row }) {
  const titleId = useId()
  const s = validationStatusStyle(row.status)
  return (
    <article
      className="nm-val-card"
      aria-labelledby={titleId}
      data-key={row.key}
      data-status={row.status}
      data-tone={s.tone}
      data-strength={s.strong ? 'strong' : 'plain'}
      style={{ borderColor: s.border }}
    >
      <header className="nm-val-card-head">
        <s.Icon size={18} aria-hidden="true" style={{ color: s.fg, flex: 'none' }} />
        <h3 id={titleId} className="nm-val-card-title">{row.species}</h3>
        <span className="nm-val-badge" data-badge style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
          <s.Icon size={14} aria-hidden="true" />
          {row.badge}
        </span>
      </header>
      <p className="nm-val-explanation" style={{ color: s.fg }}>{row.explanation}</p>
      <div className="nm-val-figures">
        <Figure label={WORDS.readsValidated} value={row.reads_text} note={`(${row.percent_validated_text})`} noteColor={s.fg} />
        <Figure label={WORDS.meanIdentity} value={row.identity_text} hint={WORDS.identityHint} />
        <Figure label={WORDS.readAlignment} value={row.read_alignment_text} hint={WORDS.readAlignmentHint} />
      </div>
      {row.detail_text ? <p className="nm-val-detail nm-val-muted">{row.detail_text}</p> : null}
      {row.percent_validated === null ? null : (
        <div
          className="nm-val-bar"
          role="progressbar"
          aria-label={OWN_WORDS.percentValidated}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={row.percent_validated}
          aria-valuetext={row.percent_validated_text}
        >
          <div style={{ width: `${Math.max(0, Math.min(100, row.percent_validated))}%`, background: s.border }} />
        </div>
      )}
      <footer className="nm-val-muted nm-val-card-foot">{WORDS.sampleLine(row.sample_id)}</footer>
    </article>
  )
}

function Choice({ label, value, options, onChange }: {
  label: string
  value: string
  options: View['status_filters']
  onChange: (value: string) => void
}) {
  const id = useId()
  return (
    <div className="nm-val-field">
      <label htmlFor={id} className="nm-val-label">{label}</label>
      <select id={id} className="nm-val-select" value={value} onChange={(e) => onChange(e.currentTarget.value)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </div>
  )
}

export interface BlastCardsProps {
  view: View
  /** The URL's texts of the card filter and sort; unknown ones read as the first choice. */
  status: string | undefined
  sort: string | undefined
  /** Write the filter or the sort into the URL; the first choice leaves its parameter out. */
  onChange: (patch: { status?: string; sort?: string }) => void
  sample: string | null
  stale: Stale
  /** The selection and view the cards belong to: "Show all" lasts while this and the filter and sort stay. */
  scope: string
}

/**
 * The BLAST results: the filter, the sort and Export Report, then the
 * cards, filtered by status and sorted in the browser over the rows the API
 * sent (no request), at most 30 until "Show all". The filter applies to the
 * cards only, as in the current interface. Drawn only when the view holds
 * BLAST results.
 */
export function BlastCards({ view, status, sort, onChange, sample, stale, scope }: BlastCardsProps) {
  const filter = chosen(status, view.status_filters)
  const order = chosen(sort, view.sort_options)
  const [showAllFor, setShowAllFor] = useState<string | null>(null)
  const showKey = `${scope}|${filter}|${order}`
  const showAll = showAllFor === showKey
  const shown = useMemo(() => {
    const rows = filter === ALL ? view.rows : view.rows.filter((r) => r.status === filter)
    return sortRows(rows, order)
  }, [view.rows, filter, order])
  const total = shown.length
  const visible = showAll || total <= CARD_CAP ? shown : shown.slice(0, CARD_CAP)
  const filterLabel = view.status_filters.find((f) => f.value === filter)?.label ?? filter
  const first = (choices: View['status_filters'], v: string) => (v === choices[0]?.value ? undefined : v)
  return (
    <div className="nm-val-results">
      <div className="nm-val-controls">
        <Choice label={WORDS.filterBy} value={filter} options={view.status_filters}
          onChange={(v) => onChange({ status: first(view.status_filters, v) })} />
        <Choice label={WORDS.sortBy} value={order} options={view.sort_options}
          onChange={(v) => onChange({ sort: first(view.sort_options, v) })} />
        <ExportLink href={validationExportHref(sample, view.batch)} stale={stale} />
      </div>
      <hr className="nm-val-rule" />
      {total === 0 ? (
        <p className="nm-val-nomatch">{WORDS.noMatch(filterLabel)}</p>
      ) : (
        <div className="nm-val-cards">
          {visible.map((r) => <ResultCard key={r.key} row={r} />)}
        </div>
      )}
      {total > visible.length ? (
        <div className="nm-val-cards-foot">
          <span className="nm-val-muted">{WORDS.showing(visible.length, total)}</span>
          <button type="button" className="nm-val-link-button" onClick={() => setShowAllFor(showKey)}>{WORDS.showAll(total)}</button>
        </div>
      ) : total > CARD_CAP ? (
        <div className="nm-val-cards-foot nm-val-muted">{WORDS.showingAll(total)}</div>
      ) : null}
    </div>
  )
}
