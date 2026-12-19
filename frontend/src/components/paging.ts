import { useState } from 'react'

// The paging of a long table: its state lives here, the controls in Pager.tsx.

/** The page sizes offered, and the one a table starts with (as the current interface's tables). */
export const PAGE_SIZES = [10, 25, 50, 100] as const
export const DEFAULT_PAGE_SIZE = 25

export interface PagerProps {
  /** The number of rows in the whole table. */
  count: number
  /** The page shown, from 0. */
  page: number
  pages: number
  size: number
  onPage: (page: number) => void
  onSize: (size: number) => void
}

/**
 * The rows of the page shown, and the pager's state: 25 rows a page until the
 * size is changed; a new size returns to the first page. `first()` returns to
 * the first page (after a new sort). A page past the end (the table shrank)
 * is read as the last page.
 */
export function usePaging<T>(rows: readonly T[]) {
  const [page, setPage] = useState(0)
  const [size, setSize] = useState<number>(DEFAULT_PAGE_SIZE)
  const pages = Math.max(1, Math.ceil(rows.length / size))
  const current = Math.min(page, pages - 1)
  const pager: PagerProps = {
    count: rows.length,
    page: current,
    pages,
    size,
    onPage: setPage,
    onSize: (n) => { setSize(n); setPage(0) },
  }
  return { shown: rows.slice(current * size, (current + 1) * size), pager, first: () => setPage(0) }
}
