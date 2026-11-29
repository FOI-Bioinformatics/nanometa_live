import { formatCount } from '../components/format'

export const NO_VALUE = 'No value'

export function valueText(v: number | null): string {
  return v === null ? NO_VALUE : formatCount(v)
}

/** The chart's numbers as a table, visually hidden but read by assistive technology. */
export function ChartTable({ title, head, rows }: {
  title: string
  head: string
  rows: { key: string; label: string; value: number | null }[]
}) {
  return (
    <table className="nm-chart-table">
      <caption>{title}</caption>
      <thead>
        <tr>
          <th scope="col">Point</th>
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
