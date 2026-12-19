import type { QcResponse } from '../api/client'
import { qcGuidanceStyle } from '../theme/tone'

type GuidanceView = QcResponse['view']['guidance']

/**
 * The guidance banner: its lead and its items or body, verbatim as sent. Its
 * tone is told by the lead words and an icon, neutral for good quality and a
 * caution for a review or an action, never green or red. With no guidance
 * (tone "none") nothing is drawn, as in the current interface.
 */
export function Guidance({ guidance }: { guidance: GuidanceView }) {
  if (guidance.tone === 'none') return null
  const s = qcGuidanceStyle(guidance.tone)
  return (
    <div
      className="nm-qc-guidance"
      data-guidance-tone={guidance.tone}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <strong>{(guidance.lead ?? '').trim()}</strong>
        {guidance.body ? <span> {guidance.body}</span> : null}
        {guidance.items.length > 0 ? (
          <ul>
            {guidance.items.map((item) => <li key={item}>{item}</li>)}
          </ul>
        ) : null}
      </div>
    </div>
  )
}
