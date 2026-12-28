import { VisuallyHidden } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { useId } from 'react'

import { staleWords } from '../components/format'
import type { Stale } from '../components/StateFrame'
import { OWN_WORDS } from './words'

/**
 * An export: a plain link to an export route of the view shown, so the
 * browser makes the request and the server names the file. While the view is
 * not current, or is being replaced by the view the operator chose, the link
 * would download something other than what is on screen: it is then a
 * disabled button that says why, as the QC export is. `subject` (an
 * organism) completes the accessible name, after the visible label.
 */
export function ExportLink({ href, label, stale, updating, subject }: {
  href: string
  label: string
  stale: Stale
  updating: boolean
  subject?: string
}) {
  const reasonId = useId()
  const named = subject === undefined ? null : <VisuallyHidden>{`: ${subject}`}</VisuallyHidden>
  if (stale !== null || updating) {
    const reason = stale !== null ? staleWords(stale.receivedAt) : OWN_WORDS.exportWhileUpdating
    return (
      <div className="nm-val-export">
        <button type="button" className="nm-val-export-off" aria-disabled="true" aria-describedby={reasonId} title={reason}>
          <IconDownload size={16} aria-hidden="true" />
          {label}
          {named}
        </button>
        <VisuallyHidden id={reasonId}>{reason}</VisuallyHidden>
      </div>
    )
  }
  return (
    <div className="nm-val-export">
      <a href={href} download>
        <IconDownload size={16} aria-hidden="true" />
        {label}
        {named}
      </a>
    </div>
  )
}
