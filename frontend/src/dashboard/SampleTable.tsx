import '../components/table.css'

import { IconArrowDown, IconArrowUp, IconCheck } from '@tabler/icons-react'
import { Fragment, useId, useMemo, useState, type ReactNode, type TdHTMLAttributes } from 'react'

import type { SampleTableResponse } from '../api/client'
import { useSampleTable } from '../api/queries'
import { Count } from '../components/Count'
import { Pager } from '../components/Pager'
import { usePaging } from '../components/paging'
import { QueryFrame } from '../components/QueryFrame'
import { StateFrame } from '../components/StateFrame'
import { SampleMark } from '../components/SampleMark'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { useSelectedSample } from '../shell/useSelectedSample'
import { sampleGradeStyle, sampleStatusStyle, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Row = SampleTableResponse['rows'][number]

/** The columns that sort: each by the number the API sent beside its text. */
type NumericKey = 'alert_count' | 'reads' | 'species' | 'bases' | 'n50' | 'match_rate'
type Sort = { key: NumericKey; direction: 'ascending' | 'descending' } | null

interface Column {
  label: string
  tip: string
  numeric?: NumericKey
  /** Sorted by a number, but its cell holds words. */
  words?: boolean
  /** Attributes of the cell itself, among them the colour of its words. */
  td?: (r: Row) => TdHTMLAttributes<HTMLTableCellElement> & Record<`data-${string}`, string>
  cell: (r: Row) => ReactNode
}

const measured = (n: number | null) => (n === null ? WORDS.noValue : <Count value={n} />)

type WordStyle = ReturnType<typeof sampleStatusStyle>

// A word sent by the API, with the icon and colour its value chooses. The
// cell itself carries them, without an element of their own: 25 rows a page
// count towards the page's element budget.
const word = (text: string, { Icon }: WordStyle) => <><Icon size={14} aria-hidden="true" />{text}</>
const wordCell = ({ tone, fg }: WordStyle) => ({ className: 'nm-st-word', 'data-tone': tone, style: { color: fg } })

const COLUMNS: Column[] = [
  { label: OWN_WORDS.columnWatched, tip: OWN_WORDS.columnWatchedTip, numeric: 'alert_count', words: true,
    cell: (r) => r.alert_text,
    td: (r) => ({
      title: r.alert_detail ?? undefined, 'data-tone': r.alert_tone,
      ...(r.alert_tone === 'neutral' ? {} : { className: 'nm-st-word', style: { color: toneStyle(r.alert_tone).fg } }),
    }) },
  { label: WORDS.columnStatus, tip: WORDS.columnStatusTip, cell: (r) => word(r.status_label, sampleStatusStyle(r.status)),
    td: (r) => ({ ...wordCell(sampleStatusStyle(r.status)), 'data-status': r.status }) },
  { label: WORDS.columnQuality, tip: WORDS.columnQualityTip, cell: (r) => word(r.grade_label, sampleGradeStyle(r.grade)),
    td: (r) => ({ ...wordCell(sampleGradeStyle(r.grade)), 'data-grade': r.grade }) },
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
  const Icon = active === 'ascending' ? IconArrowUp : active === 'descending' ? IconArrowDown : null
  return (
    <th scope="col" title={column.tip} aria-sort={active ?? 'none'} data-numeric={column.words ? undefined : ''}>
      <button type="button" className="nm-st-sort" onClick={() => onSort(key)}>
        {column.label}
        {/* Not sorted: the stylesheet draws the arrows. */}
        {Icon ? <Icon size={14} aria-hidden="true" /> : null}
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
  const [sort, setSort] = useState<Sort>(null)
  const sorted = useMemo(() => ordered(rows, sort), [rows, sort])
  const { shown, pager, first } = usePaging(sorted)

  const cycle = (key: NumericKey) => {
    first()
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
                    <button type="button" className="nm-st-select nm-st-name" onClick={(e) => { e.stopPropagation(); onSelect(r.sample) }}>
                      {isSelected ? <IconCheck size={14} aria-hidden="true" /> : null}
                      {r.display_name}
                    </button>
                    {!r.has_output ? <Fragment>{' '}<SampleMark text={SAMPLE_WORDS.noData} /></Fragment> : null}
                    {r.negative_control ? <Fragment>{' '}<SampleMark text={SAMPLE_WORDS.negativeControl} /></Fragment> : null}
                  </td>
                  {COLUMNS.map((c) => (
                    <td key={c.label} data-numeric={c.numeric && !c.words ? '' : undefined} {...c.td?.(r)}>{c.cell(r)}</td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="nm-st-hint">{WORDS.selectHint}</p>
      <Pager {...pager} />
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
