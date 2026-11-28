import { IconChevronDown, IconDownload } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState } from 'react'

import { API_BASE } from '../api/client'
import type { components } from '../api/schema'
import type { FilterValues, OrganismFilters } from './filter'
import { writeOrganismSearch } from './search'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']

const FORMATS = [
  { format: 'txt', label: WORDS.exportTxt },
  { format: 'csv', label: WORDS.exportCsv },
  { format: 'xlsx', label: WORDS.exportXlsx },
] as const

/**
 * The export route of the sample shown, with the filters as the shared rule
 * normalised them. Only a value that differs from the default is sent (the
 * server applies the same defaults); no file name is sent, so the server names
 * the file.
 */
function exportHref(
  format: string,
  sample: string | null,
  values: FilterValues,
  filters: OrganismFilters,
): string {
  const kept = writeOrganismSearch({}, values, filters)
  const params = new URLSearchParams({ format })
  const ranks = kept.ranks
  if (Array.isArray(ranks)) for (const code of ranks) params.append('ranks', String(code))
  if (kept.min !== undefined) params.set('min_abundance', String(kept.min))
  if (kept.top !== undefined) params.set('top', String(kept.top))
  const path = sample === null ? '/organisms/export' : `/samples/${encodeURIComponent(sample)}/organisms/export`
  return `${API_BASE}${path}?${params.toString()}`
}

/**
 * Three links that download the listed organisms as a text report, CSV or
 * Excel. They are plain links, so the browser makes the request. Where the
 * server would answer that there is nothing to export (a view without rows, or
 * filters that select nothing) the items are disabled and carry that sentence
 * as their title.
 */
export function ExportMenu({ view, filters, values, sample, selectedCount }: {
  view: Pick<View, 'state' | 'message'>
  filters: OrganismFilters
  values: FilterValues
  sample: string | null
  selectedCount: number
}) {
  const [open, setOpen] = useState(false)
  const listId = useId()
  const root = useRef<HTMLDivElement>(null)
  const disabledTitle = view.state !== 'ok' ? view.message : selectedCount === 0 ? filters.no_matches_message : null

  useEffect(() => {
    if (!open) return undefined
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    const outside = (e: MouseEvent) => {
      if (root.current !== null && !root.current.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('keydown', close)
    document.addEventListener('mousedown', outside)
    return () => {
      document.removeEventListener('keydown', close)
      document.removeEventListener('mousedown', outside)
    }
  }, [open])

  return (
    <div className="nm-org-export" ref={root}>
      <button
        type="button"
        className="nm-org-toggle"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen(!open)}
      >
        <IconDownload size={16} aria-hidden="true" />
        {WORDS.exportMenu}
        <IconChevronDown size={16} aria-hidden="true" />
      </button>
      {open ? (
        <ul id={listId} className="nm-org-export-list">
          {FORMATS.map(({ format, label }) => (
            <li key={format}>
              {disabledTitle === null ? (
                <a href={exportHref(format, sample, values, filters)} download onClick={() => setOpen(false)}>{label}</a>
              ) : (
                <span aria-disabled="true" title={disabledTitle}>{label}</span>
              )}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  )
}
