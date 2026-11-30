import './Pager.css'

import { useId } from 'react'

import { PAGER_WORDS } from './pagerWords'
import { PAGE_SIZES, type PagerProps } from './paging'

/**
 * Rows per page (10, 25, 50 or 100), the previous and next page and "Page N
 * of M". Not drawn while every row fits on the smallest page.
 */
export function Pager({ count, page, pages, size, onPage, onSize }: PagerProps) {
  const sizeId = useId()
  if (count <= PAGE_SIZES[0]) return null
  return (
    <div className="nm-pager">
      <label htmlFor={sizeId}>{PAGER_WORDS.rowsPerPage}</label>
      <select id={sizeId} value={size} onChange={(e) => onSize(Number(e.target.value))}>
        {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
      </select>
      <button type="button" disabled={page === 0} onClick={() => onPage(page - 1)}>{PAGER_WORDS.previousPage}</button>
      <span>{PAGER_WORDS.pageOf(page + 1, pages)}</span>
      <button type="button" disabled={page >= pages - 1} onClick={() => onPage(page + 1)}>{PAGER_WORDS.nextPage}</button>
    </div>
  )
}
