import { Button, Modal } from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { WORDS } from './words'

const COLUMNS = [
  [WORDS.helpCumulReadsLabel, WORDS.helpCumulReads],
  [WORDS.helpCumulRateLabel, WORDS.helpCumulRate],
  [WORDS.helpLatestLabel, WORDS.helpLatest],
  [WORDS.helpQLabel, WORDS.helpQ],
] as const

const INTERPRETING = [
  [WORDS.helpLowRateLabel, WORDS.helpLowRate],
  [WORDS.helpMidRateLabel, WORDS.helpMidRate],
  [WORDS.helpDivergeLabel, WORDS.helpDiverge],
  [WORDS.helpLowQLabel, WORDS.helpLowQ],
] as const

const DIALOG = [
  WORDS.dialogSources, WORDS.dialogOverTime, WORDS.dialogPerSample, WORDS.dialogFiltering,
  WORDS.dialogRemoval, WORDS.dialogClassification, WORDS.dialogFiles,
] as const

function Items({ items }: { items: readonly (readonly [string, string])[] }) {
  return (
    <ul>
      {items.map(([label, text]) => <li key={label}><strong>{label}</strong> {text}</li>)}
    </ul>
  )
}

/**
 * The page's help card and the QC Help dialog it opens, in the words of the
 * current interface. The card's classification-rate line leaves out the
 * cell colours Dash names after it (this page tells the bands apart by
 * word, QC-78); the dialog states what the charts and the lines measure and
 * that the filter is the configured one (correction C9, which Dash takes
 * too). The dialog is in the document only while it is open.
 */
export function QcHelp() {
  const [open, setOpen] = useState(false)
  const headingId = useId()
  return (
    <section className="nm-qc-help" aria-labelledby={headingId}>
      <h2 id={headingId} className="nm-qc-heading">{WORDS.helpHeading}</h2>
      <div className="nm-qc-help-columns">
        <div>
          <p className="nm-qc-help-lead">{WORDS.helpColumns}</p>
          <Items items={COLUMNS} />
        </div>
        <div>
          <p className="nm-qc-help-lead">{WORDS.helpInterpreting}</p>
          <Items items={INTERPRETING} />
        </div>
      </div>
      <Button variant="default" leftSection={<IconInfoCircle size={16} aria-hidden="true" />} onClick={() => setOpen(true)}>
        {WORDS.helpButton}
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={WORDS.dialogTitle} size="lg" withCloseButton={false}>
        <div className="nm-qc-dialog">
          {DIALOG.map((text) => <p key={text}>{text}</p>)}
        </div>
        <div className="nm-qc-dialog-actions">
          <Button variant="default" onClick={() => setOpen(false)}>{WORDS.dialogClose}</Button>
        </div>
      </Modal>
    </section>
  )
}
