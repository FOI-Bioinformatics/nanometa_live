import { IconActivity } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { perfAlertStyle } from '../theme/tone'
import { KpiRow } from './Kpis'
import { ReadTrend } from './ReadTrend'
import { WORDS } from './words'

type Performance = components['schemas']['PerformanceViewModel']
type PerfAlert = components['schemas']['PerfAlertView']

function AlertBadge({ alert }: { alert: PerfAlert }) {
  const s = perfAlertStyle(alert.level)
  return (
    <span
      className="nm-rep-badge nm-rep-badge-tone"
      data-level={alert.level}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={14} aria-hidden="true" />
      {alert.level_label}
    </span>
  )
}

/**
 * The Live Performance card of a real-time run (the page shows none in a
 * batch run): the five figures as sent, the estimate note beside them (the
 * reads figures are the pipeline's estimate from file size, not counts),
 * the reads of each batch, and at most 25 alerts with the sentence about
 * those not listed.
 */
export function PerformancePanel({ performance: p }: { performance: Performance }) {
  const headingId = useId()
  const alertsId = useId()
  const estimated = p.kpis.some((k) => k.estimated)
  return (
    <section aria-labelledby={headingId} className="nm-rep-card">
      <h2 id={headingId} className="nm-rep-heading">
        <IconActivity size={18} aria-hidden="true" />
        <span>{WORDS.livePerformance}<span className="nm-rep-qualifier">{WORDS.realtimeRun}</span></span>
      </h2>
      <div className="nm-rep-body">
        <KpiRow kpis={p.kpis} estimateNote={p.estimate_note} />
        {estimated ? <p className="nm-rep-note" data-estimate-note="">{p.estimate_note}</p> : null}
        <ReadTrend performance={p} />
        {p.alerts.length > 0 ? (
          <div className="nm-rep-alerts">
            <h3 id={alertsId} className="nm-rep-subheading">{WORDS.alerts}</h3>
            <ul aria-labelledby={alertsId} className="nm-rep-list">
              {p.alerts.map((a, i) => (
                // An alert carries no identity of its own; its place in the pipeline's list is its key.
                <li key={i} className="nm-rep-alert">
                  <AlertBadge alert={a} />
                  <span>{a.message}</span>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
        {p.alerts_hidden_note ? <p className="nm-rep-note">{p.alerts_hidden_note}</p> : null}
      </div>
    </section>
  )
}
