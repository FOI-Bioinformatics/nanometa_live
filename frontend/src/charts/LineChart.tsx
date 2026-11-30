import './charts.css'

import { formatCount } from '../components/format'
import { ChartTable } from './table'

/**
 * One point. `key` identifies it (the QC charts pass the sample): two points
 * may share a time, so the time cannot key a run or a table row. `label`,
 * when given, names the point beside its time in the table and the tooltip.
 */
type P = { key: string; label?: string; x: number; xText: string; y: number | null; text?: string }
export type MarkedRange = { from: number; to: number; text?: string }
export type LineReference = { axis: 'x' | 'y'; value: number; label: string }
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
export function LineChart({ title, points: allPoints, yLabel, caption, filled = false, xLabel = 'Sample', marked, xRange, references, listed = true }: {
  title: string
  /** `text`, when given, is written in the table in place of the formatted value. */
  points: P[]
  yLabel: string
  caption?: string
  xLabel?: string
  filled?: boolean
  /** Stretches of the x-axis drawn as caution bands; `text` is their meaning, written in the table. */
  marked?: readonly MarkedRange[]
  /** Limits the drawn x-domain; points outside are not drawn (nor listed). */
  xRange?: readonly [number, number]
  /** Labelled lines across the plot: `y` is horizontal, `x` vertical. */
  references?: readonly LineReference[]
  /**
   * False when the points are too many to read as rows (a depth profile of
   * 5,000 positions): the hidden table then holds only the marked ranges
   * and the reference lines, and the numbers that matter are stated beside
   * the chart.
   */
  listed?: boolean
}) {
  const points = xRange ? allPoints.filter((p) => p.x >= xRange[0] && p.x <= xRange[1]) : allPoints
  const xs = points.map((p) => p.x)
  const x0 = xRange ? xRange[0] : Math.min(...xs)
  const x1 = xRange ? xRange[1] : Math.max(...xs)
  const top = Math.max(0, ...points.map((p) => p.y ?? 0), ...(references ?? []).filter((r) => r.axis === 'y').map((r) => r.value))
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
  const notes = [
    ...(marked ?? []).map((m, i) => ({ key: `m${i}`, label: `${formatCount(m.from)} to ${formatCount(m.to)}`, text: m.text ?? '' })),
    ...(references ?? []).map((r, i) => ({ key: `r${i}`, label: r.label, text: `${r.axis === 'y' ? 'y' : 'x'} = ${formatCount(r.value)}` })),
  ]
  return (
    <figure className="nm-chart">
      {caption ? <figcaption className="nm-chart-caption">{caption}</figcaption> : null}
      <span className="nm-chart-ylabel">{yLabel}</span>
      <svg className="nm-chart-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <line className="nm-chart-axis" x1={PAD} y1={PAD} x2={PAD} y2={PAD + PH} />
        <line className="nm-chart-axis" x1={PAD} y1={PAD + PH} x2={W - PAD} y2={PAD + PH} />
        {(marked ?? []).map((m, i) => {
          const a = Math.max(m.from, x0)
          const b = Math.min(m.to, x1)
          if (!(b >= a) || m.to < x0 || m.from > x1) return null
          return <rect key={`m${i}`} className="nm-chart-marked" data-marked={i} x={px(a)} y={PAD} width={Math.max(px(b) - px(a), 1)} height={PH} />
        })}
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
        {(references ?? []).map((r, i) => {
          if (r.axis === 'y') {
            const y = py(r.value)
            return <line key={`r${i}`} className="nm-chart-ref" data-reference="y" x1={PAD} x2={W - PAD} y1={y} y2={y}><title>{r.label}</title></line>
          }
          if (r.value < x0 || r.value > x1) return null
          const x = px(r.value)
          return <line key={`r${i}`} className="nm-chart-ref" data-reference="x" x1={x} x2={x} y1={PAD} y2={PAD + PH}><title>{r.label}</title></line>
        })}
      </svg>
      {(references ?? []).map((r, i) => <span key={`l${i}`} className="nm-chart-ylabel nm-chart-reflabel">{r.label}</span>)}
      <div className="nm-chart-ticks" aria-hidden="true">
        <span>{points[0]?.xText}</span>
        <span>{`0 to ${formatCount(top)}`}</span>
        <span>{points[points.length - 1]?.xText}</span>
      </div>
      <ChartTable title={title} head={yLabel} xLabel={xLabel} rows={listed ? points.map((p) => ({ key: p.key, label: pointName(p), value: p.y, text: p.text })) : []} notes={notes} />
    </figure>
  )
}
