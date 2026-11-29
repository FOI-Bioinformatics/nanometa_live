import { valueText } from './text'

/** The chart's numbers as a table, visually hidden but read by assistive technology. */
export function ChartTable({ title, head, xLabel, rows }: {
  title: string
  head: string
  xLabel: string
  rows: { key: string; label: string; value: number | null }[]
}) {
  return (
    <table className="nm-chart-table">
      <caption>{title}</caption>
      <thead>
        <tr>
          <th scope="col">{xLabel}</th>
          <th scope="col">{head}</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.label}</th>
            <td>{valueText(r.value)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
