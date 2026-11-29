import { Button, Modal } from '@mantine/core'
import { IconBook } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { WORDS } from './words'

const WORKFLOW = [
  [WORDS.guideConfigureLabel, WORDS.guideConfigure],
  [WORDS.guidePrepareLabel, WORDS.guidePrepare],
  [WORDS.guideStartLabel, WORDS.guideStart],
  [WORDS.guideMonitorLabel, WORDS.guideMonitor],
  [WORDS.guideReviewLabel, WORDS.guideReview],
  [WORDS.guideExportLabel, WORDS.guideExport],
] as const

const TIPS = [WORDS.guideTipSelector, WORDS.guideTipSort, WORDS.guideTipHover, WORDS.guideTipBlast] as const

/**
 * The Organisms page's help card and the operator guide it opens, in the
 * words of the current interface. The BLAST line ends with the legend the API
 * sends (`validationLegend`, worded by badge label: this page tells the
 * levels apart by word and icon) in place of Dash's colour legend. The
 * guide's workflow names tabs and controls of the current interface
 * (Configuration, Watchlist & Preparation, Start Analysis), reached from the
 * top bar's link; its colour key and its keyboard shortcut describe what this
 * page does not have and are left out (parity rows ORG-78 and ORG-79).
 */
export function HelpCard({ validationLegend }: { validationLegend: string }) {
  const [guideOpen, setGuideOpen] = useState(false)
  const headingId = useId()
  const items = [
    [WORDS.helpWatchedLabel, WORDS.helpWatched],
    [WORDS.helpAbundanceLabel, WORDS.helpAbundance],
    [WORDS.helpSequencesLabel, WORDS.helpSequences],
    [WORDS.helpSupportLabel, WORDS.helpSupport],
    [WORDS.helpBlastLabel, `${WORDS.helpBlast} ${validationLegend}`],
  ] as const
  return (
    <section className="nm-org-help" aria-labelledby={headingId}>
      <h2 id={headingId} className="nm-org-heading">{WORDS.helpHeading}</h2>
      <p className="nm-org-help-lead">{WORDS.helpLead}</p>
      <ul>
        {items.map(([label, text]) => <li key={label}><strong>{label.trim()}</strong> <span>{text}</span></li>)}
      </ul>
      <Button variant="default" leftSection={<IconBook size={16} aria-hidden="true" />} onClick={() => setGuideOpen(true)}>
        {WORDS.viewGuide}
      </Button>
      <Modal opened={guideOpen} onClose={() => setGuideOpen(false)} title={WORDS.guideTitle} size="lg" withCloseButton={false}>
        <div className="nm-org-guide">
          <h3>{WORDS.guideWorkflow}</h3>
          <ol>
            {WORKFLOW.map(([label, text]) => <li key={label}><strong>{label.trim()}</strong> {text}</li>)}
          </ol>
          <h3>{WORDS.guideTips}</h3>
          <ul>
            {TIPS.map((tip) => <li key={tip}>{tip}</li>)}
          </ul>
        </div>
        <div className="nm-org-guide-actions">
          <Button variant="default" onClick={() => setGuideOpen(false)}>{WORDS.guideClose}</Button>
        </div>
      </Modal>
    </section>
  )
}
