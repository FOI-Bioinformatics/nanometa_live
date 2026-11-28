import { VisuallyHidden } from '@mantine/core'
import { IconStar, IconStarFilled } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { Count } from '../components/Count'
import { readSupportStyle, toneStyle, validationStyle } from '../theme/tone'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Watched = components['schemas']['WatchedRowView']
type Organism = components['schemas']['OrganismRowView']
type Badge = Watched['validation'][number]

export type CardView = Pick<View, 'read_support_labels' | 'read_support_tooltip' | 'rank_labels'>

function isWatched(row: Watched | Organism): row is Watched {
  return 'detected' in row
}

/**
 * One organism: a watched entry (detected or not) or a report row. It shows
 * what the API sent: the status and threat words (the threat's meaning as the
 * title), the annotation, the abundance bar with its text, the reads, the
 * read-support word (the explanation of the bands as its title), the rank
 * word and the validation badges (method, label, detail). A detected watched
 * card carries the red edge; read support and validation levels are never
 * green or red, they are told apart by word and icon. A list item named by
 * the organism, whose heading is an h4.
 */
export function OrganismCard({ row, view }: { row: Watched | Organism; view: CardView }) {
  const nameId = useId()
  const watched = isWatched(row)
  const detected = watched ? row.detected : row.reads > 0
  const rankWord = watched ? row.rank_label : (view.rank_labels[row.rank] ?? row.rank)
  const neutral = toneStyle('neutral')
  const edge = toneStyle(watched && detected ? 'danger' : 'neutral')
  const support = readSupportStyle(row.read_support)
  const width = detected ? Math.min(100, Math.max(0, row.abundance)) : 0
  return (
    <li
      aria-labelledby={nameId}
      className="nm-org-card"
      data-tone={watched && detected ? 'danger' : 'neutral'}
      data-undetected={detected ? undefined : ''}
      style={{ borderLeftColor: edge.border }}
    >
      <div className="nm-org-card-head">
        {watched ? (
          <>
            {detected ? <IconStarFilled size={16} aria-hidden="true" /> : <IconStar size={16} aria-hidden="true" />}
            <StatusBadge text={row.status_label} tone={detected ? 'danger' : 'neutral'} />
            <span className="nm-org-badge" data-tone="neutral" title={row.threat_meaning}
              style={{ background: neutral.bg, color: neutral.fg, borderColor: neutral.border }}>
              {row.threat_label}
            </span>
          </>
        ) : null}
      </div>
      <h4 id={nameId} className="nm-org-card-name">{row.name}</h4>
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
      {watched && row.validation.length > 0 ? (
        <div className="nm-org-validation">
          {row.validation.map((b) => <ValidationBadge key={b.method} badge={b} />)}
        </div>
      ) : null}
    </li>
  )
}

function StatusBadge({ text, tone }: { text: string; tone: 'danger' | 'neutral' }) {
  const s = toneStyle(tone)
  return (
    <span className="nm-org-badge" data-tone={tone} style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
      {text}
    </span>
  )
}

/** The method, the label and the detail Python words; the detail is the title and the description. */
function ValidationBadge({ badge }: { badge: Badge }) {
  const s = validationStyle(badge.level)
  const detailId = useId()
  return (
    <>
      <span
        className="nm-org-badge"
        data-validation={badge.level}
        data-method={badge.method}
        data-tone={s.tone}
        title={badge.detail}
        aria-describedby={detailId}
        style={{ background: s.bg, color: s.fg, borderColor: s.border }}
      >
        <s.Icon size={14} aria-hidden="true" />
        {badge.method}: {badge.label}
      </span>
      <VisuallyHidden id={detailId}>{badge.detail}</VisuallyHidden>
    </>
  )
}
