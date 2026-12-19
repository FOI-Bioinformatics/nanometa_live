import { IconArrowRight } from '@tabler/icons-react'

import type { QcResponse } from '../api/client'
import { FreshnessBadge } from '../dashboard/FreshnessBadge'
import { qcLevelStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Stage = NonNullable<QcResponse['view']['stage']>
type Slot = Stage['raw']

function SlotBox({ slot, name }: { slot: Slot; name: 'raw' | 'filtered' | 'classified' }) {
  return (
    <div className="nm-qc-slot" data-qc-slot={name}>
      <div className="nm-qc-slot-heading">{slot.heading}</div>
      <div className="nm-qc-count" data-measured={slot.count === null ? 'false' : 'true'}>{slot.count_text}</div>
      {slot.note ? <div className="nm-qc-slot-note">{slot.note}</div> : null}
      <div className="nm-qc-slot-subtitle">{slot.subtitle}</div>
    </div>
  )
}

/**
 * Raw, quality-filtered and classified reads, joined by arrows that carry
 * the share removed and the classification rate, every word and number as
 * sent. The rate's band is told by its word and icon, never by green or red.
 * The badge dates the last change of the results this server saw
 * (`data_changed_at`), aged on the server's clock by the shared age rule.
 * Without a strip (no results folder, a failed read) it waits for data, in
 * the words of the current interface.
 */
export function StageStrip({ stage, serverNow }: { stage: Stage | null; serverNow: number | null }) {
  if (stage === null) {
    return <p className="nm-qc-strip nm-qc-waiting">{WORDS.waitingForData}</p>
  }
  const rate = qcLevelStyle(stage.classification_rate.level)
  return (
    <div className="nm-qc-strip">
      <FreshnessBadge changedAt={stage.data_changed_at} serverNow={serverNow} />
      <div className="nm-qc-slots" role="group" aria-label={OWN_WORDS.stripName}>
        <SlotBox slot={stage.raw} name="raw" />
        <div className="nm-qc-arrow">
          <IconArrowRight size={18} aria-hidden="true" />
          <span className="nm-qc-delta" data-qc-delta="filter">{stage.filter_delta_text}</span>
        </div>
        <SlotBox slot={stage.filtered} name="filtered" />
        <div className="nm-qc-arrow">
          <IconArrowRight size={18} aria-hidden="true" />
          <span
            className="nm-qc-delta"
            data-qc-delta="rate"
            data-level={stage.classification_rate.level}
            data-tone={rate.tone}
            style={{ color: rate.fg }}
          >
            <rate.Icon size={14} aria-hidden="true" />
            <span>{stage.classification_rate.text}</span>
            <span className="nm-qc-band">{stage.classification_rate.label}</span>
          </span>
        </div>
        <SlotBox slot={stage.classified} name="classified" />
      </div>
    </div>
  )
}
