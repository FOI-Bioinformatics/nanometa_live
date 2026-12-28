import { IconStar, IconStarFilled } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { Count } from '../components/Count'
import { ValidationBadge } from '../components/ValidationBadge'
import type { Opening } from '../report/opening'
import { useReportOpener } from '../report/opener'
import { readSupportStyle, toneStyle } from '../theme/tone'
import { targetKey, useValidateOpener, type ValidateTarget } from './validationTasks'
import { useWatch, type WatchRequest } from './watch'
import { WatchStar } from './WatchStar'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Watched = components['schemas']['WatchedRowView']
type Organism = components['schemas']['OrganismRowView']

export type CardView = Pick<View, 'read_support_labels' | 'read_support_tooltip' | 'rank_labels' | 'watch_ranks'>

function isWatched(row: Watched | Organism): row is Watched {
  return 'detected' in row
}

/**
 * One organism: a watched entry (detected or not) or a report row. It shows
 * what the API sent: the status and threat words (the threat's meaning as the
 * title), the annotation, the abundance bar with its text, the reads, the
 * read-support word (the explanation of the bands as its title), the rank
 * word and the badges of its validation result (method, label, detail), when it has one. A detected watched
 * card carries the red edge; read support and validation levels are never
 * green or red, they are told apart by word and icon. Inside a ReportHost a
 * Details control opens the Pathogen Report: a watched card by its
 * `entry_key` (none when the manager holds no such entry), a report row by its
 * taxid. Validate, where the server says the organism can be validated,
 * opens the validation dialog. The star puts a report row on the watchlist and
 * takes a watched card's own entry off it; where it cannot be pressed
 * (outside the shell, or a card whose entry the server does not name) a
 * watched card keeps it as a mark. A list item named by
 * the organism, whose heading is an h4 under a subheading (`level` 4) or an h3 directly under a section's h2 (`level` 3).
 */
export function OrganismCard({ row, view, level = 4 }: { row: Watched | Organism; view: CardView; level?: 3 | 4 }) {
  const Heading = level === 3 ? 'h3' : 'h4'
  const nameId = useId()
  const watched = isWatched(row)
  const detected = watched ? row.detected : row.reads > 0
  const rankWord = watched ? row.rank_label : (view.rank_labels[row.rank] ?? row.rank)
  const neutral = toneStyle('neutral')
  const edge = toneStyle(watched && detected ? 'danger' : 'neutral')
  const support = readSupportStyle(row.read_support)
  const width = detected ? Math.min(100, Math.max(0, row.abundance)) : 0
  const openReport = useReportOpener()
  const opening = reportOpening(row)
  const openValidation = useValidateOpener()
  const target = validateTarget(row)
  const star = useWatch() === null ? null : watchRequest(row, view)
  return (
    <li
      aria-labelledby={nameId}
      className="nm-org-card"
      data-tone={watched && detected ? 'danger' : 'neutral'}
      data-undetected={detected ? undefined : ''}
      style={{ borderLeftColor: edge.border }}
    >
      <div className="nm-org-card-head">
        {star !== null ? (
          <WatchStar name={row.name} organism={watched ? row.counted_taxid : row.taxid} request={star} />
        ) : null}
        {watched ? (
          <>
            {star !== null ? null : detected
              ? <span data-star="filled"><IconStarFilled size={16} aria-hidden="true" /></span>
              : <span data-star="empty"><IconStar size={16} aria-hidden="true" /></span>}
            <StatusBadge text={row.status_label} tone={detected ? 'danger' : 'neutral'} />
            <span className="nm-org-badge" data-tone="neutral" title={row.threat_meaning}
              style={{ background: neutral.bg, color: neutral.fg, borderColor: neutral.border }}>
              {row.threat_label}
            </span>
          </>
        ) : null}
      </div>
      <Heading id={nameId} className="nm-org-card-name">{row.name}</Heading>
      {watched && row.annotation !== '' ? <p className="nm-org-annotation">{row.annotation}</p> : null}
      <div className="nm-org-bar" aria-hidden="true">
        <div className="nm-org-bar-fill" data-bar-fill data-watched={watched && detected ? '' : undefined} style={{ width: `${width}%` }} />
      </div>
      <p className="nm-org-line">{detected ? WORDS.ofAllSequences(row.abundance_text) : WORDS.notDetected}</p>
      <p className="nm-org-line">
        {detected ? (
          <><strong><Count value={row.reads} /></strong> {WORDS.sequencesIdentifiedAfter}</>
        ) : WORDS.notDetectedInSample}
      </p>
      <div className="nm-org-support">
        <span
          className="nm-org-badge"
          data-read-support={row.read_support}
          data-tone={support.tone}
          title={view.read_support_tooltip}
          style={{ background: support.bg, color: support.fg, borderColor: support.border }}
        >
          <support.Icon size={14} aria-hidden="true" />
          {view.read_support_labels[row.read_support]}
        </span>
        {detected ? <span>{WORDS.identifiedAt(rankWord)}</span> : null}
      </div>
      {row.validation.length > 0 ? (
        <div className="nm-org-validation">
          {row.validation.map((b) => (
            <ValidationBadge key={b.method} status={b.level} method={b.method} label={b.label} detail={b.detail} detailVisible />
          ))}
        </div>
      ) : null}
      {/* A plain button, one element per card, as on the alert cards. */}
      {openReport !== null && opening !== null ? (
        <button
          type="button"
          className="nm-report-control-button nm-org-report"
          aria-describedby={nameId}
          onClick={() => openReport(opening)}
        >
          {WORDS.details}
        </button>
      ) : null}
      {openValidation !== null && target !== null ? (
        <button
          type="button"
          className="nm-report-control-button nm-org-report"
          aria-describedby={nameId}
          data-validate={targetKey(target)}
          onClick={() => openValidation(target)}
        >
          {WORDS.validate}
        </button>
      ) : null}
    </li>
  )
}

/** What a card's Validate asks for: the number its reads are counted under, and a watched card's entry (R20). */
function validateTarget(row: Watched | Organism): Omit<ValidateTarget, 'sample'> | null {
  if (!row.can_validate) return null
  const { name, reads } = row
  if (!isWatched(row)) return { taxid: row.taxid, name, reads }
  if (row.counted_taxid === undefined || row.counted_taxid === null) return null
  return { taxid: row.counted_taxid, entryId: row.entry_id ?? undefined, name, reads }
}

/** What a card's star asks for: its own entry off (two entries can be counted under one number), or a row's organism on, where alerts are raised for its rank (the API's list). */
function watchRequest(row: Watched | Organism, view: CardView): WatchRequest | null {
  if (!isWatched(row)) return row.watched || view.watch_ranks.includes(row.rank) ? { kind: 'row', taxid: row.taxid, watched: true } : null
  return row.entry_id === undefined || row.entry_id === null ? null
    : { kind: 'entry', entryId: row.entry_id, watched: false }
}

/** What a card's Details opens: a watched card's entry, or a report row's taxid. */
function reportOpening(row: Watched | Organism): Opening | null {
  if (!isWatched(row)) return { kind: 'organism', key: row.taxid }
  return row.entry_key === undefined || row.entry_key === null ? null : { kind: 'watched', key: row.entry_key }
}

function StatusBadge({ text, tone }: { text: string; tone: 'danger' | 'neutral' }) {
  const s = toneStyle(tone)
  return (
    <span className="nm-org-badge" data-tone={tone} style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      {text}
    </span>
  )
}
