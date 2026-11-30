import { formatCount } from '../components/format'
import { NO_VALUE, valueText } from './text'

/** The chart's numbers as a table, visually hidden but read by assistive technology. */
export function ChartTable({ title, head, xLabel, rows, ranges, reference, notes }: {
  title: string
  head: string
  xLabel: string
  /** `text` and `rangeText` replace the formatting of the value and the range when given. */
  rows: { key: string; label: string; value: number | null; text?: string; rangeText?: string }[]
  ranges?: readonly ({ low: number; high: number } | null)[]
  reference?: { value: number; label: string }
  /** Extra rows after the values (marked ranges, reference lines): a name and a text, both passed in. */
  notes?: readonly { key: string; label: string; text: string }[]
}) {
  return (
    <table className="nm-chart-table">
      <caption>{title}{reference ? `. ${reference.label}: ${formatCount(reference.value)}` : ''}</caption>
      <thead>
        <tr>
          <th scope="col">{xLabel}</th>
          <th scope="col">{head}</th>
          {ranges ? <th scope="col">Range</th> : null}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={r.key}>
            <th scope="row">{r.label}</th>
            <td>{r.text ?? valueText(r.value)}</td>
            {ranges ? <td>{ranges[i] ? r.rangeText ?? `${formatCount(ranges[i]!.low)}-${formatCount(ranges[i]!.high)}` : NO_VALUE}</td> : null}
          </tr>
        ))}
      </tbody>
      {notes?.length ? (
        <tfoot>
          {notes.map((n) => (
            <tr key={n.key}>
              <th scope="row">{n.label}</th>
              <td colSpan={ranges ? 2 : 1}>{n.text}</td>
            </tr>
          ))}
        </tfoot>
      ) : null}
    </table>
  )
}
