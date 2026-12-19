import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import { useId, useState } from 'react'

import type { QcResponse } from '../api/client'
import { WORDS } from './words'

type Line = QcResponse['view']['technical'][number]

/** The four groups of the current interface, by the lines' keys (Dash's output ids), in its order. */
const GROUPS: readonly { heading: string; note?: string; keys: readonly string[] }[] = [
  { heading: WORDS.groupFiltering, keys: ['qc-reads-pre-filtering', 'qc-reads-passed', 'qc-reads-removed'] },
  { heading: WORDS.groupRemoval, note: WORDS.removalNote, keys: ['qc-low-quality', 'qc-too-short', 'qc-low-complexity'] },
  { heading: WORDS.groupClassification, keys: ['qc-classified-reads', 'qc-unclassified-reads'] },
  { heading: WORDS.groupFiles, keys: ['qc-processed-files', 'qc-waiting-files'] },
]
const GROUPED: ReadonlySet<string> = new Set(GROUPS.flatMap((g) => g.keys))

/**
 * The technical statistics: a closed section, as in the current interface,
 * whose content exists in the document only while it is open. Each of the
 * ten lines is the API's text, under the current interface's four headings.
 */
export function TechnicalStats({ lines }: { lines: readonly Line[] }) {
  const [open, setOpen] = useState(false)
  const buttonId = useId()
  const panelId = useId()
  const Chevron = open ? IconChevronDown : IconChevronRight
  return (
    <section className="nm-qc-disclosure">
      <h2 className="nm-qc-disclosure-heading">
        <button
          type="button"
          id={buttonId}
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          onClick={() => setOpen((o) => !o)}
        >
          <Chevron size={16} aria-hidden="true" />
          <span>{WORDS.technicalTitle}</span>
        </button>
      </h2>
      {open ? (
        <div id={panelId} role="region" aria-labelledby={buttonId} className="nm-qc-disclosure-body">
          <p className="nm-qc-lead">{WORDS.technicalLead}</p>
          {GROUPS.map((g) => (
            <div key={g.heading} className="nm-qc-group">
              <h3>{g.heading}</h3>
              {g.note ? <p className="nm-qc-lead">{g.note}</p> : null}
              {lines.filter((l) => g.keys.includes(l.key)).map((l) => (
                <p key={l.key} className="nm-qc-line" data-qc-line={l.key}>{l.text}</p>
              ))}
            </div>
          ))}
          {lines.filter((l) => !GROUPED.has(l.key)).map((l) => (
            <p key={l.key} className="nm-qc-line" data-qc-line={l.key}>{l.text}</p>
          ))}
        </div>
      ) : null}
    </section>
  )
}
