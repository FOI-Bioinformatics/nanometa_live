import './charts.css'

import { formatCount } from '../components/format'
import { ChartTable } from './table'
import { NO_VALUE } from './text'

const W = 600
const H = 180
const PAD = 4
const PW = W - 2 * PAD
const PH = H - 2 * PAD
// At most this many axis labels are drawn, so that they do not overlap.
const MAX_LABELS = 12

/**
 * One bar per value. A null value has no bar and keeps its label (and its
 * title), never a zero-height bar. Axis labels are thinned to every n-th; the
 * table holds every label.
 */
export function BarChart({ title, bars, yLabel, caption, xLabel = 'Sample' }: {
  title: string
  bars: { key: string; label: string; value: number | null }[]
  yLabel: string
  caption?: string
  xLabel?: string
}) {
  const n = bars.length
  const top = Math.max(0, ...bars.map((b) => b.value ?? 0))
  const slot = n > 0 ? PW / n : PW
  const step = Math.max(1, Math.ceil(n / MAX_LABELS))
  return (
    <figure className="nm-chart">
      {caption ? <figcaption className="nm-chart-caption">{caption}</figcaption> : null}
      <span className="nm-chart-ylabel">{yLabel}</span>
      <svg className="nm-chart-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <line className="nm-chart-axis" x1={PAD} y1={PAD} x2={PAD} y2={PAD + PH} />
        <line className="nm-chart-axis" x1={PAD} y1={PAD + PH} x2={W - PAD} y2={PAD + PH} />
        {bars.map((b, i) => {
          const text = `${b.label}: ${b.value === null ? NO_VALUE : formatCount(b.value)}`
          const x = Math.round((PAD + i * slot + slot * 0.1) * 10) / 10
          const width = Math.round(slot * 0.8 * 10) / 10
          if (b.value === null) {
            // No bar, but a transparent slot so hovering the gap shows the mark.
            return (
              <rect key={b.key} className="nm-chart-gap" data-gap={b.key} x={x} y={PAD} width={width} height={PH}>
                <title>{text}</title>
              </rect>
            )
          }
          const h = top > 0 ? (b.value / top) * PH : 0
          return (
            <rect
              key={b.key}
              className="nm-chart-bar"
              data-bar={b.key}
              x={x}
              y={Math.round((PAD + PH - h) * 10) / 10}
              width={width}
              height={Math.round(h * 10) / 10}
            >
              <title>{text}</title>
            </rect>
          )
        })}
      </svg>
      <div className="nm-chart-axis-labels" style={{ gridTemplateColumns: `repeat(${n}, 1fr)` }} aria-hidden="true">
        {bars.map((b, i) => (i % step === 0
          ? <span key={b.key} data-axis-label="" style={{ gridColumn: `${i + 1} / span ${Math.min(step, n - i)}` }}>{b.label}</span>
          : null))}
      </div>
      <ChartTable title={title} head={yLabel} xLabel={xLabel} rows={bars} />
    </figure>
  )
}
