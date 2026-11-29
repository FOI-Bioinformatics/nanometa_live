import { useId, useState } from 'react'

import type { components } from '../api/schema'
import { formatCount } from '../components/format'
import { OWN_WORDS, WORDS } from './words'

type Performance = components['schemas']['PerformanceViewModel']

// The chart's box, in viewBox units; the SVG scales to its container's width.
const W = 600
const H = 180
const LEFT = 56
const RIGHT = 8
const TOP = 8
const BOTTOM = 24
const PLOT_W = W - LEFT - RIGHT
const PLOT_H = H - TOP - BOTTOM

type Point = { x: number; y: number }

/**
 * The points of each run of consecutive values, scaled to `top` (the largest
 * value): a value the API sends as null ends a run, so a missing batch is a
 * gap in the line, never a zero.
 */
function runs(values: readonly (number | null)[], top: number): Point[][] {
  const n = values.length
  const out: Point[][] = []
  let run: Point[] = []
  values.forEach((v, i) => {
    if (v === null) {
      if (run.length) out.push(run)
      run = []
      return
    }
    const x = LEFT + (n === 1 ? PLOT_W / 2 : (i * PLOT_W) / (n - 1))
    const y = TOP + PLOT_H - (top > 0 ? (v / top) * PLOT_H : 0)
    run.push({ x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10 })
  })
  if (run.length) out.push(run)
  return out
}

/**
 * The pipeline's estimated reads of each batch: an SVG polyline of the
 * numbers the API sends, the batches numbered from `first_batch`, the axis
 * labels, the window ("Batches 151 to 250 of 250") and its note as sent.
 *
 * The chart is decorative to assistive technology (aria-hidden): the same
 * numbers are in a table with a caption and column headers, which a control
 * below the chart shows. The table is mounted only while shown, so the page
 * holds no more than the chart until it is asked for (up to 2,000 rows).
 */
export function ReadTrend({ performance: p }: { performance: Performance }) {
  const [open, setOpen] = useState(false)
  const tableId = useId()
  const values = p.batch_reads
  if (values.length === 0) return null
  const top = Math.max(0, ...values.filter((v): v is number => v !== null))
  const last = p.first_batch + values.length - 1
  return (
    <div className="nm-rep-trend">
      <figure className="nm-rep-trend-figure">
        <figcaption className="nm-rep-trend-caption">
          <span className="nm-rep-trend-window">{p.batch_reads_window}</span>
          {p.batch_reads_note ? <span className="nm-rep-note">{p.batch_reads_note}</span> : null}
        </figcaption>
        <div className="nm-rep-trend-plot">
          <span className="nm-rep-axis-label nm-rep-axis-y">{p.reads_axis_label}</span>
          <svg
            className="nm-rep-trend-chart"
            viewBox={`0 0 ${W} ${H}`}
            preserveAspectRatio="none"
            aria-hidden="true"
            focusable="false"
          >
            <line className="nm-rep-axis" x1={LEFT} y1={TOP} x2={LEFT} y2={TOP + PLOT_H} />
            <line className="nm-rep-axis" x1={LEFT} y1={TOP + PLOT_H} x2={W - RIGHT} y2={TOP + PLOT_H} />
            <text className="nm-rep-tick" x={LEFT - 6} y={TOP + 10} textAnchor="end">{formatCount(top)}</text>
            <text className="nm-rep-tick" x={LEFT - 6} y={TOP + PLOT_H} textAnchor="end">{formatCount(0)}</text>
            <text className="nm-rep-tick" x={LEFT} y={H - 6} textAnchor="start">{formatCount(p.first_batch)}</text>
            <text className="nm-rep-tick" x={W - RIGHT} y={H - 6} textAnchor="end">{formatCount(last)}</text>
            {runs(values, top).map((run) => (run.length === 1
              ? <circle key={`${run[0].x}`} className="nm-rep-trend-point" cx={run[0].x} cy={run[0].y} r={3} />
              : <polyline key={`${run[0].x}`} className="nm-rep-trend-line" points={run.map((q) => `${q.x},${q.y}`).join(' ')} />))}
          </svg>
          <span className="nm-rep-axis-label nm-rep-axis-x">{p.batch_axis_label}</span>
        </div>
      </figure>
      <button
        type="button"
        className="nm-rep-toggle"
        aria-expanded={open}
        aria-controls={tableId}
        onClick={() => setOpen(!open)}
      >
        {OWN_WORDS.trendTable}
      </button>
      {open ? (
        <div className="nm-rep-scroll nm-rep-trend-table">
          <table id={tableId} className="nm-rep-table">
            <caption>{p.batch_reads_window}</caption>
            <thead>
              <tr>
                <th scope="col">{p.batch_axis_label}</th>
                <th scope="col" data-numeric="">{p.reads_axis_label}</th>
              </tr>
            </thead>
            <tbody>
              {values.map((v, i) => (
                <tr key={p.first_batch + i}>
                  <th scope="row">{formatCount(p.first_batch + i)}</th>
                  <td data-numeric="">{v === null ? WORDS.noValue : formatCount(v)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  )
}
