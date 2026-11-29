import { IconArrowDown, IconArrowUp, IconArrowsSort, IconCheck } from '@tabler/icons-react'
import { Fragment, useId, useMemo, useState, type ReactNode } from 'react'

import type { SampleTableResponse } from '../api/client'
import { useSampleTable } from '../api/queries'
import { Count } from '../components/Count'
import { QueryFrame } from '../components/QueryFrame'
import { StateFrame } from '../components/StateFrame'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { useSelectedSample } from '../shell/useSelectedSample'
import { sampleGradeStyle, sampleStatusStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Row = SampleTableResponse['rows'][number]

/** The columns that sort: each by the number the API sent beside its text. */
type NumericKey = 'reads' | 'species' | 'bases' | 'n50' | 'match_rate'
type Sort = { key: NumericKey; direction: 'ascending' | 'descending' } | null

interface Column {
  label: string
  tip: string
  numeric?: NumericKey
  cell: (r: Row) => ReactNode
}

const PAGE_SIZES = [10, 25, 50, 100] as const
const DEFAULT_PAGE_SIZE = 25

const measured = (n: number | null) => (n === null ? WORDS.noValue : <Count value={n} />)

/** A word sent by the API, with the icon and colour its value chooses. */
function Word({ text, style, attr }: { text: string; style: ReturnType<typeof sampleStatusStyle>; attr: Record<string, string> }) {
  return (
    <span className="nm-st-word" data-tone={style.tone} style={{ color: style.fg }} {...attr}>
      <style.Icon size={14} aria-hidden="true" />
      {text}
    </span>
  )
}

const COLUMNS: Column[] = [
  { label: WORDS.columnStatus, tip: WORDS.columnStatusTip,
    cell: (r) => <Word text={r.status_label} style={sampleStatusStyle(r.status)} attr={{ 'data-status': r.status }} /> },
  { label: WORDS.columnQuality, tip: WORDS.columnQualityTip,
    cell: (r) => <Word text={r.grade_label} style={sampleGradeStyle(r.grade)} attr={{ 'data-grade': r.grade }} /> },
  { label: WORDS.columnReads, tip: WORDS.columnReadsTip, numeric: 'reads', cell: (r) => measured(r.reads) },
  { label: WORDS.columnSpecies, tip: WORDS.columnSpeciesTip, numeric: 'species', cell: (r) => measured(r.species) },
  { label: WORDS.columnBases, tip: WORDS.columnBasesTip, numeric: 'bases', cell: (r) => r.bases_text },
  { label: WORDS.columnN50, tip: WORDS.columnN50Tip, numeric: 'n50', cell: (r) => r.n50_text },
  { label: WORDS.columnMatchRate, tip: WORDS.columnMatchRateTip, numeric: 'match_rate', cell: (r) => r.match_rate_text },
]

/** Rows in the order sent, or by one numeric column; a value not measured sorts last either way. */
function ordered(rows: readonly Row[], sort: Sort): Row[] {
  if (sort === null) return [...rows]
  const sign = sort.direction === 'ascending' ? 1 : -1
  return [...rows].sort((a, b) => {
    const x = a[sort.key]
    const y = b[sort.key]
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    return sign * (x - y)
  })
}

function SortHeader({ column, sort, onSort }: { column: Column; sort: Sort; onSort: (key: NumericKey) => void }) {
  const key = column.numeric
  if (key === undefined) return <th scope="col" title={column.tip}>{column.label}</th>
  const active = sort?.key === key ? sort.direction : undefined
  const Icon = active === 'ascending' ? IconArrowUp : active === 'descending' ? IconArrowDown : IconArrowsSort
  return (
    <th scope="col" title={column.tip} aria-sort={active ?? 'none'} data-numeric="">
      <button type="button" className="nm-st-sort" onClick={() => onSort(key)}>
        {column.label}
        <Icon size={14} aria-hidden="true" />
      </button>
    </th>
  )
}

/**
 * One row per sample, in the order the API sends, with the current
 * interface's columns: the words (status, grade) and number texts are shown
 * as sent, a count not measured is "--". The numeric columns sort by the
 * number sent (a header cycles ascending, descending and the order sent);
 * the columns of words do not sort. A click on a row, or Enter on its sample
 * name, selects that sample; the selected row carries a check mark and
 * aria-current. 25 rows a page, 10, 25, 50 or 100 offered.
 */
export function SampleTable({ rows, selected, onSelect }:
  { rows: readonly Row[]; selected: string | null; onSelect: (sample: string) => void }) {
  const headingId = useId()
  const sizeId = useId()
  const [sort, setSort] = useState<Sort>(null)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState<number>(DEFAULT_PAGE_SIZE)
  const sorted = useMemo(() => ordered(rows, sort), [rows, sort])
  const pages = Math.max(1, Math.ceil(sorted.length / size))
  const current = Math.min(page, pages - 1)
  const shown = sorted.slice(current * size, (current + 1) * size)

  const cycle = (key: NumericKey) => {
    setPage(0)
    if (sort?.key !== key) setSort({ key, direction: 'ascending' })
    else if (sort.direction === 'ascending') setSort({ key, direction: 'descending' })
    else setSort(null)
  }

  return (
    <div className="nm-st">
      <div className="nm-st-head">
        <h2 id={headingId} className="nm-section-heading">{WORDS.sampleDetails}</h2>
        <span className="nm-st-count">{WORDS.sampleCount(rows.length)}</span>
      </div>
      <div className="nm-st-scroll">
        <table className="nm-st-table" aria-labelledby={headingId}>
          <thead>
            <tr>
              <th scope="col" title={WORDS.columnSampleTip} className="nm-st-sticky">{WORDS.columnSample}</th>
              {COLUMNS.map((c) => <SortHeader key={c.label} column={c} sort={sort} onSort={cycle} />)}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const isSelected = r.sample === selected
              return (
                <tr key={r.sample} aria-current={isSelected ? 'true' : undefined} onClick={() => onSelect(r.sample)}>
                  <td className="nm-st-sticky">
                    <button type="button" className="nm-st-select" onClick={(e) => { e.stopPropagation(); onSelect(r.sample) }}>
                      {isSelected ? <IconCheck size={14} aria-hidden="true" /> : null}
                      <span className="nm-st-name">{r.display_name}</span>
                    </button>
                    {!r.has_output ? <Fragment>{' '}<SampleMark text={SAMPLE_WORDS.noData} /></Fragment> : null}
                    {r.negative_control ? <Fragment>{' '}<SampleMark text={SAMPLE_WORDS.negativeControl} /></Fragment> : null}
                  </td>
                  {COLUMNS.map((c) => <td key={c.label} data-numeric={c.numeric ? '' : undefined}>{c.cell(r)}</td>)}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="nm-st-hint">{WORDS.selectHint}</p>
      {rows.length > PAGE_SIZES[0] ? (
        <div className="nm-st-pager">
          <label htmlFor={sizeId}>{OWN_WORDS.rowsPerPage}</label>
          <select id={sizeId} value={size} onChange={(e) => { setSize(Number(e.target.value)); setPage(0) }}>
            {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
          <button type="button" disabled={current === 0} onClick={() => setPage(current - 1)}>{OWN_WORDS.previousPage}</button>
          <span>{OWN_WORDS.pageOf(current + 1, pages)}</span>
          <button type="button" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>{OWN_WORDS.nextPage}</button>
        </div>
      ) : null}
    </div>
  )
}

/**
 * The sample table on the Dashboard, from GET /dashboard/samples. A table the
 * server could not build is its `error` sentence; a table without rows says
 * so; the selection is the `sample` search parameter.
 */
export function DashboardSampleTable() {
  const query = useSampleTable()
  const [selected, setSelected] = useSelectedSample()
  return (
    <section aria-label={WORDS.sampleDetails} className="nm-section">
      <QueryFrame
        query={query}
        errorText={OWN_WORDS.sampleTableError}
        emptyText={OWN_WORDS.noSamplesInTable}
        isEmpty={(d) => d.rows.length === 0 && d.error === null}
      >
        {(d) => (d.error !== null
          ? <StateFrame state="error" errorText={d.error}>{null}</StateFrame>
          : <SampleTable rows={d.rows} selected={selected} onSelect={setSelected} />)}
      </QueryFrame>
    </section>
  )
}
