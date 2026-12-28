import { IconExternalLink } from '@tabler/icons-react'
import { useId } from 'react'

import type { PathogenReportResponse } from '../api/client'
import { WORDS } from './words'

type Reference = PathogenReportResponse['report']['references'][number]

/**
 * The external references the API sent, and only those (the server decides
 * which record each one points at). Each opens in a new tab without a
 * referrer and without access to this page; nothing is fetched from them.
 * Nothing is shown when the report carries none.
 */
export function ReferenceLinks({ links }: { links: readonly Reference[] }) {
  const labelId = useId()
  if (links.length === 0) return null
  return (
    <section className="nm-report-section" aria-labelledby={labelId}>
      <h3 id={labelId} className="nm-report-heading">{WORDS.references}</h3>
      <ul className="nm-report-refs">
        {links.map((link) => (
          <li key={`${link.label}|${link.url}`}>
            <a href={link.url} target="_blank" rel="noopener noreferrer" className="nm-report-ref">
              <IconExternalLink size={14} aria-hidden="true" />
              {link.label}
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}
