import '../components/table.css'

import { IconArrowDown, IconArrowUp, IconArrowsSort } from '@tabler/icons-react'
import { Fragment, useId, useMemo, useState, type ReactNode } from 'react'

import type { QcTableResponse } from '../api/client'
import { useQcTable } from '../api/queries'
import { NO_VALUE } from '../charts/text'
import { Count } from '../components/Count'
import { Pager } from '../components/Pager'
import { usePaging } from '../components/paging'
import { QueryFrame } from '../components/QueryFrame'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { qcLevelStyle, qcStatusStyle, qcSectionStateStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Table = QcTableResponse['table']
type Row = Table['rows'][number]
type Banded = Row['rate_cumul']

/**
 * What a column sorts by: always a number the API sent. `position` is the
 * server's order (the Sample column), `status_rank` orders the statuses
 * (Issue first; No Data, which has no rate, counts as not measured); null is
 * a value not measured and sorts last either way.
 */
type SortKey = 'position' | 'reads_cumul' | 'rate_cumul' | 'reads_latest' | 'rate_latest' | 'mean_q' | 'status_rank'
type Sort = { key: SortKey; direction: 'ascending' | 'descending' } | null

const NUMBER: Record<SortKey, (r: Row) => number | null> = {
  position: (r) => r.position,
  reads_cumul: (r) => r.reads_cumul,
  rate_cumul: (r) => r.rate_cumul.value,
  reads_latest: (r) => r.reads_latest,
  rate_latest: (r) => r.rate_latest.value,
  mean_q: (r) => r.mean_q.value,
  // No Data has no classification rate to rank: it sorts last, as a value not measured.
  status_rank: (r) => (r.status === 'no_data' ? null : r.status_rank),
}

/** Rows in the order sent, or by one column's number; a value not measured sorts last either way. */
function ordered(rows: readonly Row[], sort: Sort): Row[] {
  if (sort === null) return [...rows]
  const value = NUMBER[sort.key]
  const sign = sort.direction === 'ascending' ? 1 : -1
  return [...rows].sort((a, b) => {
    const x = value(a)
    const y = value(b)
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    return sign * (x - y)
  })
}

const reads = (n: number | null) => (n === null ? NO_VALUE : <Count value={n} />)

/** A band as sent: the level's icon with the text, then the band word; never green or red. */
function Band({ banded }: { banded: Banded }) {
  const s = qcLevelStyle(banded.level)
  return (
    <span className="nm-qc-st-band" data-level={banded.level} data-tone={s.tone} style={{ color: s.fg }}>
      <s.Icon size={14} aria-hidden="true" />
      <span>{banded.text}</span>
      <span className="nm-qc-st-word">{banded.label}</span>
    </span>
  )
}

function Status({ row }: { row: Row }) {
  const s = qcStatusStyle(row.status)
  return (
    <span className="nm-qc-st-band" data-qc-status={row.status} data-tone={s.tone} style={{ color: s.fg }}>
      <s.Icon size={14} aria-hidden="true" />
      {row.status_label}
    </span>
  )
}

function SortButton({ label, sortKey, sort, onSort }:
  { label: string; sortKey: SortKey; sort: Sort; onSort: (key: SortKey) => void }) {
  const active = sort?.key === sortKey ? sort.direction : undefined
  const Icon = active === 'ascending' ? IconArrowUp : active === 'descending' ? IconArrowDown : IconArrowsSort
  return (
    <button type="button" className="nm-st-sort" onClick={() => onSort(sortKey)}>
      {label}
      <Icon size={14} aria-hidden="true" />
    </button>
  )
}

/** `numeric` aligns a column's figures to the right; the Status column holds words. */
interface Column { label: string; tip: string; key: SortKey; cell: (r: Row) => ReactNode; numeric?: boolean }

const CUMULATIVE: Column[] = [
  { label: WORDS.columnFilteredReads, tip: WORDS.tipCumulReads, key: 'reads_cumul', numeric: true, cell: (r) => reads(r.reads_cumul) },
  { label: WORDS.columnRate, tip: WORDS.tipCumulRate, key: 'rate_cumul', numeric: true, cell: (r) => <Band banded={r.rate_cumul} /> },
]
const LATEST: Column[] = [
  { label: WORDS.columnFilteredReads, tip: WORDS.tipLatestReads, key: 'reads_latest', numeric: true, cell: (r) => reads(r.reads_latest) },
  { label: WORDS.columnRate, tip: WORDS.tipLatestRate, key: 'rate_latest', numeric: true, cell: (r) => <Band banded={r.rate_latest} /> },
]
const MEAN_Q: Column = { label: WORDS.columnMeanQ, tip: WORDS.tipMeanQ, key: 'mean_q', numeric: true, cell: (r) => <Band banded={r.mean_q} /> }
const STATUS: Column = { label: WORDS.columnStatus, tip: WORDS.tipStatus, key: 'status_rank', cell: (r) => <Status row={r} /> }
const BODY: Column[] = [...CUMULATIVE, ...LATEST, MEAN_Q, STATUS]

/**
 * The Sample Breakdown: one row per sample in the order the API sends, under
 * the current interface's two column groups (Cumulative, Latest batch). A
 * count not measured is "--"; a band and a status are their word and icon,
 * in a neutral or caution tone. Every column sorts by the number sent (a
 * header cycles ascending, descending and the order sent): Sample by the
 * server's position, Status by the rank sent. 25 rows a page.
 */
export function QcSampleTable({ rows }: { rows: readonly Row[] }) {
  const headingId = useId()
  const [sort, setSort] = useState<Sort>(null)
  const sorted = useMemo(() => ordered(rows, sort), [rows, sort])
  const { shown, pager, first } = usePaging(sorted)
  const cycle = (key: SortKey) => {
    first()
    if (sort?.key !== key) setSort({ key, direction: 'ascending' })
    else if (sort.direction === 'ascending') setSort({ key, direction: 'descending' })
    else setSort(null)
  }
  const ariaSort = (key: SortKey) => (sort?.key === key ? sort.direction : 'none')
  const leaf = (c: Column, rowSpan?: number) => (
    <th key={c.key} scope="col" rowSpan={rowSpan} title={c.tip} aria-sort={ariaSort(c.key)} data-numeric={c.numeric ? '' : undefined}>
      <SortButton label={c.label} sortKey={c.key} sort={sort} onSort={cycle} />
    </th>
  )
  return (
    <div className="nm-qc-st">
      <div className="nm-qc-st-head">
        <h3 id={headingId}>{WORDS.breakdownTitle}</h3>
        <p className="nm-qc-lead">{WORDS.breakdownSubtitle}</p>
      </div>
      <div className="nm-st-scroll">
        <table className="nm-st-table nm-qc-st-table" aria-labelledby={headingId}>
          <thead>
            <tr>
              <th scope="col" rowSpan={2} className="nm-st-sticky" aria-sort={ariaSort('position')}>
                <SortButton label={WORDS.columnSample} sortKey="position" sort={sort} onSort={cycle} />
              </th>
              <th scope="colgroup" colSpan={2} className="nm-qc-st-group">{WORDS.groupCumulative}</th>
              <th scope="colgroup" colSpan={2} className="nm-qc-st-group">{WORDS.groupLatest}</th>
              {leaf(MEAN_Q, 2)}
              {leaf(STATUS, 2)}
            </tr>
            <tr>{[...CUMULATIVE, ...LATEST].map((c) => leaf(c))}</tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.sample}>
                <td className="nm-st-sticky">
                  <span className="nm-qc-st-name">{r.display_name}</span>
                  {r.negative_control ? <Fragment>{' '}<SampleMark text={SAMPLE_WORDS.negativeControl} /></Fragment> : null}
                </td>
                {BODY.map((c) => <td key={c.key} data-numeric={c.numeric ? '' : undefined}>{c.cell(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="nm-st-hint">{WORDS.breakdownFootnote}</p>
      <Pager {...pager} />
    </div>
  )
}

/** A table that holds no rows, in the words the API sent; a failed build is an alert. */
function TableNotice({ table }: { table: Table }) {
  const s = qcSectionStateStyle(table.state)
  return (
    <p
      className="nm-qc-notice"
      data-view-state={table.state}
      data-tone={s.tone}
      role={table.state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span>{table.message}</span>
    </p>
  )
}

/**
 * The Sample Breakdown section from GET /qc/samples, under the current
 * interface's heading. It covers the whole run and does not follow the
 * selected sample.
 */
export function QcSampleBreakdown() {
  const query = useQcTable()
  return (
    <section className="nm-qc-section" aria-label={WORDS.breakdownTitle}>
      <h2 className="nm-qc-heading">
        {WORDS.perSampleHeading}
        <span className="nm-qc-qualifier">{WORDS.perSampleQualifier}</span>
      </h2>
      <QueryFrame query={query} errorText={OWN_WORDS.tableError}>
        {(d) => (d.table.state === 'ok' && d.table.rows.length > 0
          ? <QcSampleTable rows={d.table.rows} />
          : <TableNotice table={d.table} />)}
      </QueryFrame>
    </section>
  )
}
