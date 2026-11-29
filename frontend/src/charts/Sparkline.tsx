import './charts.css'

const W = 120
const H = 28
const PAD = 2

/** A small line of `values` on a scale of 0 to `max`, with a labelled dashed line at each reference. */
export function Sparkline({ values, refs, max }: {
  values: readonly number[]
  refs: readonly { y: number; label: string }[]
  max: number
}) {
  const py = (y: number) => Math.round((PAD + (H - 2 * PAD) * (1 - (max > 0 ? Math.min(Math.max(y, 0), max) / max : 0))) * 10) / 10
  const n = values.length
  const pts = values.map((v, i) => `${Math.round((PAD + (n === 1 ? (W - 2 * PAD) / 2 : (i * (W - 2 * PAD)) / (n - 1))) * 10) / 10},${py(v)}`)
  return (
    <span className="nm-chart-spark">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true" focusable="false">
        {refs.map((r) => (
          <line key={r.label} className="nm-chart-ref" data-ref={r.label} x1={PAD} x2={W - PAD} y1={py(r.y)} y2={py(r.y)} />
        ))}
        {n > 1 ? <polyline className="nm-chart-line" points={pts.join(' ')} /> : null}
        {n === 1 ? <line className="nm-chart-point" x1={pts[0].split(',')[0]} x2={pts[0].split(',')[0]} y1={py(values[0])} y2={py(values[0])} /> : null}
      </svg>
      <span className="nm-chart-spark-refs">
        {refs.map((r) => <span key={r.label}>{r.label}</span>)}
      </span>
    </span>
  )
}
