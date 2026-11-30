import './charts.css'

import { formatCount } from '../components/format'
import { ChartTable } from './table'

/**
 * One point. `key` identifies it (the QC charts pass the sample): two points
 * may share a time, so the time cannot key a run or a table row. `label`,
 * when given, names the point beside its time in the table and the tooltip.
 */
type P = { key: string; label?: string; x: number; xText: string; y: number | null }
type Q = { key: string; name: string; x: number; xText: string; y: number }

/** The point's name: its label and its time, or its time alone. */
const pointName = (p: { label?: string; xText: string }) => (p.label ? `${p.label}, ${p.xText}` : p.xText)

// Viewbox units. The SVG is stretched to its box, so it holds only strokes of
// fixed width; a lone value is a zero-length round-capped stroke.
const W = 600
const H = 180
const PAD = 4
const PW = W - 2 * PAD
const PH = H - 2 * PAD

/**
 * A line of the numbers the API sends. A null y ends a run, so a missing value
 * is a gap, never a zero. The same numbers are in a hidden table.
 */
export function LineChart({ title, points, yLabel, caption, filled = false, xLabel = 'Sample' }: {
  title: string
  points: P[]
  yLabel: string
  caption?: string
  xLabel?: string
  filled?: boolean
}) {
  const xs = points.map((p) => p.x)
  const x0 = Math.min(...xs)
  const x1 = Math.max(...xs)
  const top = Math.max(0, ...points.map((p) => p.y ?? 0))
  const px = (x: number) => Math.round((PAD + (x1 === x0 ? PW / 2 : ((x - x0) / (x1 - x0)) * PW)) * 10) / 10
  const py = (y: number) => Math.round((PAD + PH - (top > 0 ? (y / top) * PH : 0)) * 10) / 10
  const runs: Q[][] = []
  let run: Q[] = []
  for (const p of points) {
    if (p.y === null) {
      if (run.length) runs.push(run)
      run = []
    } else run.push({ key: p.key, name: pointName(p), x: p.x, xText: p.xText, y: p.y })
  }
  if (run.length) runs.push(run)
  return (
    <figure className="nm-chart">
      {caption ? <figcaption className="nm-chart-caption">{caption}</figcaption> : null}
      <span className="nm-chart-ylabel">{yLabel}</span>
      <svg className="nm-chart-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <line className="nm-chart-axis" x1={PAD} y1={PAD} x2={PAD} y2={PAD + PH} />
        <line className="nm-chart-axis" x1={PAD} y1={PAD + PH} x2={W - PAD} y2={PAD + PH} />
        {runs.map((r) => {
          const key = r[0].key
          if (r.length === 1) {
            return (
              <line key={key} className="nm-chart-point" data-lone-point="" x1={px(r[0].x)} y1={py(r[0].y)} x2={px(r[0].x)} y2={py(r[0].y)}>
                <title>{`${r[0].name}: ${formatCount(r[0].y)}`}</title>
              </line>
            )
          }
          const pts = r.map((q) => `${px(q.x)},${py(q.y)}`).join(' ')
          return (
            <g key={key}>
              {filled ? <polygon className="nm-chart-area" points={`${px(r[0].x)},${PAD + PH} ${pts} ${px(r[r.length - 1].x)},${PAD + PH}`} /> : null}
              <polyline className="nm-chart-line" points={pts}>
                <title>{`${r[0].name} to ${r[r.length - 1].name}`}</title>
              </polyline>
            </g>
          )
        })}
      </svg>
      <div className="nm-chart-ticks" aria-hidden="true">
        <span>{points[0]?.xText}</span>
        <span>{`0 to ${formatCount(top)}`}</span>
        <span>{points[points.length - 1]?.xText}</span>
      </div>
      <ChartTable title={title} head={yLabel} xLabel={xLabel} rows={points.map((p) => ({ key: p.key, label: pointName(p), value: p.y }))} />
    </figure>
  )
}
