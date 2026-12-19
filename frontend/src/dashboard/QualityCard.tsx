import type { DashboardResponse } from '../api/client'
import { qualityStyle } from '../theme/tone'
import { WORDS } from './words'

type Quality = DashboardResponse['view']['quality']

/**
 * The Sample Quality card: the level's word as sent, the mean read quality's
 * text ("Q17.3", absent when none was measured) and the label. The level
 * chooses the icon and the colour, which is never green or red (a quality
 * grade is not a verdict). It describes the whole results folder, whatever
 * sample is selected, as in the current interface.
 */
export function QualityCard({ quality }: { quality: Quality }) {
  const s = qualityStyle(quality.level)
  return (
    <div
      className="nm-tile nm-quality"
      data-quality-level={quality.level}
      data-tone={s.tone}
      style={{ borderColor: s.border }}
    >
      <s.Icon size={28} aria-hidden="true" className="nm-tile-icon" style={{ color: s.fg }} />
      <p className="nm-tile-value">
        <span style={{ color: s.fg }}>{quality.label}</span>
        {quality.mean_q_text ? <span className="nm-quality-q">{quality.mean_q_text}</span> : null}
      </p>
      <p className="nm-tile-label">{WORDS.sampleQuality}</p>
    </div>
  )
}
