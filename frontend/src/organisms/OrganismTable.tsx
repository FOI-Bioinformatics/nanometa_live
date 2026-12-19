import { IconArrowDown, IconArrowUp, IconArrowsSort } from '@tabler/icons-react'
import { useId, useMemo, useState } from 'react'

import type { components } from '../api/schema'
import { Count } from '../components/Count'
import { PAGER_WORDS } from '../components/pagerWords'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Row = components['schemas']['OrganismRowView']

const TABLE_PAGE_SIZE = 25

type Key = 'name' | 'rank' | 'reads' | 'abundance'
type Sort = { key: Key; direction: 'ascending' | 'descending' } | null

const COLUMNS: { key: Key; label: string; numeric: boolean }[] = [
  { key: 'name', label: WORDS.columnName, numeric: false },
  { key: 'rank', label: WORDS.columnRank, numeric: false },
  { key: 'reads', label: WORDS.columnReads, numeric: true },
  { key: 'abundance', label: WORDS.columnAbundance, numeric: true },
]

/**
 * The selected rows as a table: name, classification level (the API's word),
 * reads and abundance (the API's text). A header cycles ascending, descending
 * and back to the order of the rows; reads and abundance sort as numbers
 * (`reads`, `abundance`), name and level as their text. 25 rows a page.
 */
export function OrganismTable({ rows, view }: { rows: readonly Row[]; view: Pick<View, 'rank_labels'> }) {
  const headingId = useId()
  const [sort, setSort] = useState<Sort>(null)
  const [page, setPage] = useState(0)
  const [seen, setSeen] = useState('')
  // A different set of rows starts again at the first page.
  const rowsKey = rows.map((r) => r.taxid).join(',')
  if (rowsKey !== seen) {
    setSeen(rowsKey)
    setPage(0)
  }
  const rankWord = (r: Row) => view.rank_labels[r.rank] ?? r.rank

  const ordered = useMemo(() => {
    if (sort === null) return [...rows]
    const sign = sort.direction === 'ascending' ? 1 : -1
    const value = (r: Row): number | string => (sort.key === 'rank' ? (view.rank_labels[r.rank] ?? r.rank) : r[sort.key])
    return [...rows].sort((a, b) => {
      const x = value(a)
      const y = value(b)
      return sign * (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y)))
    })
  }, [rows, sort, view.rank_labels])

  const pages = Math.max(1, Math.ceil(ordered.length / TABLE_PAGE_SIZE))
  const current = Math.min(page, pages - 1)
  const shown = ordered.slice(current * TABLE_PAGE_SIZE, (current + 1) * TABLE_PAGE_SIZE)

  const cycle = (key: Key) => {
    setPage(0)
    if (sort?.key !== key) setSort({ key, direction: 'ascending' })
    else if (sort.direction === 'ascending') setSort({ key, direction: 'descending' })
    else setSort(null)
  }

  return (
    <section aria-labelledby={headingId} className="nm-org-table-section">
      <h2 id={headingId} className="nm-org-heading">{WORDS.tableHeading}</h2>
      <p className="nm-org-muted">{WORDS.tableIntro}</p>
      <table className="nm-org-table">
        <thead>
          <tr>
            {COLUMNS.map((c) => {
              const active = sort?.key === c.key ? sort.direction : undefined
              const Icon = active === 'ascending' ? IconArrowUp : active === 'descending' ? IconArrowDown : IconArrowsSort
              return (
                <th key={c.key} scope="col" aria-sort={active ?? 'none'} data-numeric={c.numeric ? '' : undefined}>
                  <button type="button" className="nm-org-sort" onClick={() => cycle(c.key)}>
                    {c.label}
                    <Icon size={14} aria-hidden="true" />
                  </button>
                </th>
              )
            })}
          </tr>
        </thead>
        <tbody>
          {shown.map((r) => (
            <tr key={r.taxid}>
              <td>{r.name}</td>
              <td>{rankWord(r)}</td>
              <td data-numeric=""><Count value={r.reads} /></td>
              <td data-numeric="">{r.abundance_text}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {pages > 1 ? (
        <div className="nm-org-pager">
          <button type="button" className="nm-org-toggle" disabled={current === 0} onClick={() => setPage(current - 1)}>
            {PAGER_WORDS.previousPage}
          </button>
          <span>{PAGER_WORDS.pageOf(current + 1, pages)}</span>
          <button type="button" className="nm-org-toggle" disabled={current >= pages - 1} onClick={() => setPage(current + 1)}>
            {PAGER_WORDS.nextPage}
          </button>
        </div>
      ) : null}
    </section>
  )
}
