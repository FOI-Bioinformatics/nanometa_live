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
 * table holds every label. A bar's `text` and `rangeText`, when given, are
 * written in its title and the table in place of the browser's formatting of
 * the numbers (a text the API sends).
 */
export function BarChart({ title, bars, yLabel, caption, xLabel = 'Sample', ranges, reference, marker, xDomain }: {
  title: string
  bars: { key: string; label: string; value: number | null; tone?: 'neutral' | 'caution'; text?: string; rangeText?: string }[]
  /** Aligned with bars; null draws nothing. */
  ranges?: readonly ({ low: number; high: number } | null)[]
  /** A labelled line across the plot, at a value of the same scale as the bars. */
  reference?: { value: number; label: string }
  /** A labelled vertical line, at a value of `xDomain`. */
  marker?: { value: number; label: string }
  /** The x-values the bars span, left edge to right edge; the default is bar positions, 0 to the number of bars. */
  xDomain?: readonly [number, number]
  yLabel: string
  caption?: string
  xLabel?: string
}) {
  const n = bars.length
  const top = Math.max(
    0,
    ...bars.map((b) => b.value ?? 0),
    ...(ranges ?? []).map((r) => r?.high ?? 0),
    reference?.value ?? 0,
  )
  const yOf = (v: number) => Math.round((PAD + PH - (top > 0 ? (v / top) * PH : 0)) * 10) / 10
  const slot = n > 0 ? PW / n : PW
  const [d0, d1] = xDomain ?? [0, n]
  const mx = marker && d1 > d0 && marker.value >= d0 && marker.value <= d1
    ? Math.round((PAD + ((marker.value - d0) / (d1 - d0)) * PW) * 10) / 10
    : null
  const step = Math.max(1, Math.ceil(n / MAX_LABELS))
  return (
    <figure className="nm-chart">
      {caption ? <figcaption className="nm-chart-caption">{caption}</figcaption> : null}
      <span className="nm-chart-ylabel">{yLabel}</span>
      <svg className="nm-chart-svg" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <line className="nm-chart-axis" x1={PAD} y1={PAD} x2={PAD} y2={PAD + PH} />
        <line className="nm-chart-axis" x1={PAD} y1={PAD + PH} x2={W - PAD} y2={PAD + PH} />
        {bars.map((b, i) => {
          const range = ranges?.[i] ?? null
          const value = b.text ?? (b.value === null ? NO_VALUE : formatCount(b.value))
          const span = range ? b.rangeText ?? `${formatCount(range.low)} to ${formatCount(range.high)}` : null
          const text = `${b.label}: ${value}${span ? `, range ${span}` : ''}`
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
              data-tone={b.tone ?? 'neutral'}
              x={x}
              y={Math.round((PAD + PH - h) * 10) / 10}
              width={width}
              height={Math.round(h * 10) / 10}
            >
              <title>{text}</title>
            </rect>
          )
        })}
        {bars.map((b, i) => {
          const r = ranges?.[i]
          if (!r || b.value === null) return null
          const cx = Math.round((PAD + i * slot + slot / 2) * 10) / 10
          return (
            <line key={b.key} className="nm-chart-range" data-range={b.key} x1={cx} x2={cx} y1={yOf(r.low)} y2={yOf(r.high)} />
          )
        })}
        {reference ? (
          <line className="nm-chart-ref" data-reference="" x1={PAD} x2={W - PAD} y1={yOf(reference.value)} y2={yOf(reference.value)}>
            <title>{`${reference.label}: ${formatCount(reference.value)}`}</title>
          </line>
        ) : null}
        {marker && mx !== null ? (
          <line className="nm-chart-ref" data-marker="" x1={mx} x2={mx} y1={PAD} y2={PAD + PH}>
            <title>{`${marker.label}: ${formatCount(marker.value)}`}</title>
          </line>
        ) : null}
      </svg>
      {marker ? <span className="nm-chart-ylabel nm-chart-reflabel">{marker.label}</span> : null}
      {reference ? <span className="nm-chart-ylabel">{reference.label}</span> : null}
      <div className="nm-chart-axis-labels" style={{ gridTemplateColumns: `repeat(${n}, 1fr)` }} aria-hidden="true">
        {bars.map((b, i) => (i % step === 0
          ? <span key={b.key} data-axis-label="" title={b.label} style={{ gridColumn: `${i + 1} / span ${Math.min(step, n - i)}` }}>{b.label}</span>
          : null))}
      </div>
      <ChartTable title={title} head={yLabel} xLabel={xLabel} rows={bars} ranges={ranges} reference={reference}
        notes={marker ? [{ key: 'marker', label: marker.label, text: `x = ${formatCount(marker.value)}` }] : undefined} />
    </figure>
  )
}
