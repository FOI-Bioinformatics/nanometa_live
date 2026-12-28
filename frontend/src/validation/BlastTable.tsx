import '../components/table.css'

import { IconArrowDown, IconArrowUp, IconArrowsSort } from '@tabler/icons-react'
import { useMemo, useState, type ReactNode } from 'react'

import type { ValidationResponse } from '../api/client'
import { NO_VALUE } from '../charts/text'
import { Count } from '../components/Count'
import { Pager } from '../components/Pager'
import { usePaging } from '../components/paging'
import { validationStatusStyle } from '../theme/tone'
import { sortRows } from './cards'
import { WORDS } from './words'

type Row = ValidationResponse['view']['rows'][number]

/**
 * What a column sorts by: a number the API sent, or a text for the three
 * columns of names. A number not measured (null) sorts last either way.
 */
type Value = number | string | null
type Sort = { key: string; direction: 'ascending' | 'descending' } | null

interface Column {
  key: string
  label: string
  tip?: string
  numeric?: boolean
  value: (r: Row) => Value
  cell: (r: Row) => ReactNode
}

const count = (n: number | null) => (n === null ? NO_VALUE : <Count value={n} />)
const text = (t: string) => (t === '' ? NO_VALUE : t)

function Status({ row }: { row: Row }) {
  const s = validationStatusStyle(row.status)
  return (
    <span className="nm-val-cell-status" data-status={row.status} data-tone={s.tone} style={{ color: s.fg }}>
      <s.Icon size={14} aria-hidden="true" />
      {row.badge}
    </span>
  )
}

// The current interface's twelve columns, its headers and its tooltips
// (Species, Sample and Status have none). Status shows the badge word and
// sorts by the rank sent (Confirmed first); the identity range sorts by its
// minimum.
const COLUMNS: Column[] = [
  { key: 'species', label: WORDS.colSpecies, value: (r) => r.species, cell: (r) => r.species },
  { key: 'sample', label: WORDS.colSample, value: (r) => r.sample_id, cell: (r) => r.sample_id },
  { key: 'total', label: WORDS.colTotal, tip: WORDS.tipTotal, numeric: true, value: (r) => r.total_reads, cell: (r) => count(r.total_reads) },
  { key: 'confirmed', label: WORDS.colConfirmed, tip: WORDS.tipConfirmed, numeric: true, value: (r) => r.validated_reads, cell: (r) => count(r.validated_reads) },
  { key: 'confirmed_pct', label: WORDS.colConfirmedPct, tip: WORDS.tipConfirmedPct, numeric: true, value: (r) => r.percent_validated, cell: (r) => r.percent_validated_text },
  { key: 'match', label: WORDS.colMatch, tip: WORDS.tipMatch, numeric: true, value: (r) => r.identity_mean, cell: (r) => r.identity_text },
  { key: 'range', label: WORDS.colRange, tip: WORDS.tipRange, numeric: true, value: (r) => r.identity_min, cell: (r) => text(r.identity_range_text) },
  { key: 'align', label: WORDS.colAlign, tip: WORDS.tipAlign, numeric: true, value: (r) => r.alignment_length_mean, cell: (r) => r.alignment_length_mean_text },
  { key: 'read_alignment', label: WORDS.colReadAlignment, tip: WORDS.tipReadAlignment, numeric: true, value: (r) => r.read_alignment, cell: (r) => r.read_alignment_text },
  { key: 'reference', label: WORDS.colReference, tip: WORDS.tipReference, value: (r) => r.reference_accession || null, cell: (r) => text(r.reference_accession) },
  { key: 'genome', label: WORDS.colGenome, tip: WORDS.tipGenome, numeric: true, value: (r) => r.reference_length, cell: (r) => count(r.reference_length) },
  { key: 'status', label: WORDS.colStatus, value: (r) => r.status_rank, cell: (r) => <Status row={r} /> },
]

const BY_KEY = new Map(COLUMNS.map((c) => [c.key, c]))

function compare(x: Value, y: Value): number {
  if (typeof x === 'number' && typeof y === 'number') return x - y
  const a = String(x)
  const b = String(y)
  return a < b ? -1 : a > b ? 1 : 0
}

/** The current interface's order (status, then Confirmed %), or one column's values; null last either way. */
function ordered(rows: readonly Row[], sort: Sort): Row[] {
  const base = sortRows(rows, 'percent_validated')
  if (sort === null) return base
  const value = (BY_KEY.get(sort.key) as Column).value
  const sign = sort.direction === 'ascending' ? 1 : -1
  return base.sort((a, b) => {
    const x = value(a)
    const y = value(b)
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    return sign * compare(x, y)
  })
}

function SortButton({ column, sort, onSort }: { column: Column; sort: Sort; onSort: (key: string) => void }) {
  const active = sort?.key === column.key ? sort.direction : undefined
  const Icon = active === 'ascending' ? IconArrowUp : active === 'descending' ? IconArrowDown : IconArrowsSort
  return (
    <button type="button" className="nm-st-sort" onClick={() => onSort(column.key)}>
      {column.label}
      <Icon size={14} aria-hidden="true" />
    </button>
  )
}

/**
 * The Detailed Results table: one row per BLAST result under the current
 * interface's twelve columns, in its order (status, then Confirmed %). A
 * header cycles ascending, descending and that order; the columns sort by
 * the numbers the API sent (the names by their text), a value not measured
 * last. 25 rows a page, with 10, 25, 50 and 100 offered. No request: the
 * rows are the view's.
 */
export function BlastTable({ rows }: { rows: readonly Row[] }) {
  const [sort, setSort] = useState<Sort>(null)
  const sorted = useMemo(() => ordered(rows, sort), [rows, sort])
  const { shown, pager, first } = usePaging(sorted)
  const cycle = (key: string) => {
    first()
    if (sort?.key !== key) setSort({ key, direction: 'ascending' })
    else if (sort.direction === 'ascending') setSort({ key, direction: 'descending' })
    else setSort(null)
  }
  return (
    <div className="nm-val-table">
      <div className="nm-st-scroll">
        <table className="nm-st-table" aria-label={WORDS.tableTitle}>
          <thead>
            <tr>
              {COLUMNS.map((c) => (
                <th key={c.key} scope="col" title={c.tip} data-numeric={c.numeric ? '' : undefined}
                  aria-sort={sort?.key === c.key ? sort.direction : 'none'}>
                  <SortButton column={c} sort={sort} onSort={cycle} />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key} data-key={r.key}>
                {COLUMNS.map((c) => <td key={c.key} data-numeric={c.numeric ? '' : undefined}>{c.cell(r)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager {...pager} />
    </div>
  )
}
