import { IconAlertTriangle } from '@tabler/icons-react'
import { useId } from 'react'

import type { ValidationConsensusResponse } from '../api/client'
import type { Stale } from '../components/StateFrame'
import type { ValidationSearch } from '../router'
import { consensusLevelStyle, toneStyle, validationConsensusStateStyle } from '../theme/tone'
import { DiagnosisNotice, ErrorNotice } from './BlastSummary'
import type { ExportHrefs } from './cards'
import { chosenConsensus, consensusFastaHref, consensusSamples } from './consensus'
import { ExportLink } from './ExportLink'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationConsensusResponse['consensus']
type Row = View['rows'][number]

/** The section without a consensus row: the title and sentence the API sends. */
function ConsensusStateNotice({ state, title, message }: {
  state: Exclude<View['consensus_state'], 'results'>
  title: string
  message: string
}) {
  const s = validationConsensusStateStyle(state)
  return (
    <div className="nm-val-notice" data-consensus-state={state} data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      <s.Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <p className="nm-val-notice-title"><strong>{title}</strong></p>
        <p>{message}</p>
      </div>
    </div>
  )
}

/**
 * The choice of a consensus result: a sample (its label as the API sends
 * it), then one of that sample's results (its label as sent), as the
 * coverage choice. Choosing a sample chooses its first result.
 */
function ResultChoice({ view, chosen, onChoose }: { view: View; chosen: Row | null; onChoose: (key: string) => void }) {
  const sampleId = useId()
  const organismId = useId()
  const legendId = useId()
  const samples = consensusSamples(view)
  const current = samples.find((s) => s.sample === chosen?.sample_id)
  return (
    <fieldset className="nm-val-fieldset nm-val-read-choice" aria-labelledby={legendId}>
      <legend id={legendId} className="nm-val-label">{WORDS.consensusChoice}</legend>
      <div className="nm-val-field">
        <label htmlFor={sampleId} className="nm-val-label">{OWN_WORDS.consensusSample}</label>
        <select id={sampleId} className="nm-val-select" value={current?.sample ?? ''}
          onChange={(e) => {
            const first = samples.find((s) => s.sample === e.currentTarget.value)?.rows[0]
            if (first !== undefined) onChoose(first.key)
          }}>
          {current === undefined ? <option value="" disabled>{WORDS.consensusPlaceholder}</option> : null}
          {samples.map((s) => <option key={s.sample} value={s.sample}>{s.label}</option>)}
        </select>
      </div>
      <div className="nm-val-field">
        <label htmlFor={organismId} className="nm-val-label">{OWN_WORDS.consensusOrganism}</label>
        <select id={organismId} className="nm-val-select" value={chosen?.key ?? ''} onChange={(e) => onChoose(e.currentTarget.value)}>
          {chosen === null ? <option value="" disabled>{WORDS.consensusPlaceholder}</option> : null}
          {(current?.rows ?? []).map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
        </select>
      </div>
    </fieldset>
  )
}

/**
 * One result's statistics: the badges in the API's order, each with its
 * text and label, a caution (V19) amber with an icon and described by the
 * API's sentence; the caption. A result without a consensus shows the
 * API's warning instead, a caution.
 */
function ConsensusStats({ row }: { row: Row }) {
  const cautionId = useId()
  if (row.warning !== null) {
    const s = toneStyle('caution')
    return (
      <div className="nm-val-notice" data-consensus-warning="" data-tone="caution"
        style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
        <IconAlertTriangle size={20} aria-hidden="true" style={{ flex: 'none' }} />
        <p>{row.warning}</p>
      </div>
    )
  }
  return (
    <div className="nm-val-cons-stats">
      <ul className="nm-val-cons-badges">
        {row.badges.map((b) => {
          const s = consensusLevelStyle(b.level)
          const caution = b.level === 'caution' && row.caution_text !== null
          return (
            <li key={b.label} className="nm-val-cons-badge" data-consensus-badge="" data-level={b.level} data-tone={s.tone}
              aria-describedby={caution ? cautionId : undefined}
              style={b.level === 'neutral' ? undefined : { background: s.bg, color: s.fg, borderColor: s.border }}>
              <strong className="nm-val-figure-value">{s.Icon ? <s.Icon size={16} aria-hidden="true" /> : null}{b.text}</strong>
              <small className={b.level === 'neutral' ? 'nm-val-muted' : undefined}>{b.label}</small>
            </li>
          )
        })}
      </ul>
      {row.caution_text ? (
        <p id={cautionId} className="nm-val-cons-caution" data-tone="caution" style={{ color: toneStyle('caution').fg }}>
          {row.caution_text}
        </p>
      ) : null}
      {row.caption ? <p className="nm-val-muted" data-consensus-caption="">{row.caption}</p> : null}
    </div>
  )
}

export interface ConsensusTabProps {
  data: ValidationConsensusResponse
  /** The URL's settings: the chosen result (`consensus`). */
  search: ValidationSearch
  onChange: (patch: Partial<ValidationSearch>) => void
  stale: Stale
  /** Where Download FASTA leads; the API's route of the chosen result unless given. */
  fastaHref?: ExportHrefs['fasta']
}

/**
 * The Consensus sub-tab: the state the API describes (the Validation view's
 * diagnosis, a failed read, or why no consensus is shown, V17), or the
 * result choice (the API's default, the first result with a sequence, when
 * the URL names none), the chosen result's statistics and, when its FASTA
 * is on disk, Download FASTA (the API's route, which names the file); a
 * sequence whose FASTA is not on disk is stated in the API's words. A
 * chosen result that has left the view is stated and nothing is shown in
 * its place.
 */
export function ConsensusTab({ data, search, onChange, stale, fastaHref = consensusFastaHref }: ConsensusTabProps) {
  const view = data.consensus
  if (view.state === 'error') return <ErrorNotice message={view.message} />
  if (view.state === 'diagnostic' && view.diagnosis !== null) return <DiagnosisNotice diagnosis={view.diagnosis} />
  // The API's sentence under the single-batch view: the consensus is of the run so far.
  const horizon = view.horizon_note ? <p className="nm-val-muted" data-consensus-horizon="">{view.horizon_note}</p> : null
  if (view.state !== 'ok' || view.consensus_state !== 'results') {
    const state = view.consensus_state === 'results' ? 'none' : view.consensus_state
    return (
      <>
        {horizon}
        <ConsensusStateNotice state={state} title={view.consensus_title ?? ''} message={view.consensus_message ?? view.message} />
      </>
    )
  }
  const { row, gone } = chosenConsensus(view, search.consensus)
  return (
    <>
      {horizon}
      <div className="nm-val-controls">
        <ResultChoice view={view} chosen={row} onChoose={(key) => onChange({ consensus: key })} />
        {row?.fasta_available ? (
          <ExportLink href={fastaHref(row)} label={WORDS.downloadFasta} stale={stale} updating={false} subject={row.label} />
        ) : null}
      </div>
      {gone ? <p className="nm-val-muted" role="status" data-consensus-gone="">{OWN_WORDS.resultGone}</p> : null}
      {row === null ? null : (
        <div className="nm-val-cons-detail" data-consensus-key={row.key}>
          <ConsensusStats row={row} />
          {row.fasta_note ? <p className="nm-val-muted" data-fasta-note="">{row.fasta_note}</p> : null}
        </div>
      )}
    </>
  )
}
