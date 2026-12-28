import { Button, Modal } from '@mantine/core'
import { IconHelpCircle } from '@tabler/icons-react'
import { useState } from 'react'

import { OWN_WORDS, WORDS } from './words'

const METRICS = [
  [WORDS.helpSequencesLabel, WORDS.helpSequences],
  [WORDS.helpQualityLabel, WORDS.helpQuality],
  [WORDS.helpOrganismsLabel, WORDS.helpOrganisms],
  [WORDS.helpRunTimeLabel, WORDS.helpRunTime],
] as const

const THREAT_LEVELS = [
  [WORDS.threatCritical, WORDS.threatCriticalMeaning],
  [WORDS.threatHigh, WORDS.threatHighMeaning],
  [WORDS.threatModerate, WORDS.threatModerateMeaning],
  [WORDS.threatLow, WORDS.threatLowMeaning],
] as const

/**
 * The Dashboard's Help control and its dialog, in the words of the current
 * interface's help dialog (dashboard-help-modal) where they describe this
 * page: the verdict banner (its colour sentence corrected for this page's
 * colours), the pathogen alerts, the four figures, the sample table, and the
 * threat levels, each named by its word (no colour). The parts that describe
 * controls this page does not have (the Sample Details accordion, the
 * Refresh button) are left out (parity rows DASH-63 and DASH-64).
 */
export function DashboardHelp() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button variant="subtle" size="xs" leftSection={<IconHelpCircle size={16} aria-hidden="true" />} onClick={() => setOpen(true)}>
        {WORDS.help}
      </Button>
      <Modal opened={open} onClose={() => setOpen(false)} title={WORDS.helpTitle} size="lg" withCloseButton={false}>
        <div className="nm-help">
          <h3>{WORDS.helpVerdictHeading}</h3>
          <p>{WORDS.helpVerdictLead}</p>
          <p>{OWN_WORDS.helpVerdictColours}</p>
          <h3>{WORDS.helpAlertsHeading}</h3>
          <p>{WORDS.helpAlerts}</p>
          <h3>{WORDS.helpMetricsHeading}</h3>
          <ul>
            {METRICS.map(([label, text]) => <li key={label}><strong>{label.trim()}</strong> {text}</li>)}
          </ul>
          <h3>{WORDS.sampleDetails}</h3>
          <p>{WORDS.helpSampleRow}</p>
          <h3>{WORDS.helpThreatHeading}</h3>
          <p>{WORDS.helpThreatLead}</p>
          <dl className="nm-help-levels">
            {THREAT_LEVELS.map(([label, meaning]) => (
              <div key={label}><dt><span className="nm-help-level">{label}</span></dt><dd>{meaning}</dd></div>
            ))}
          </dl>
        </div>
        <div className="nm-help-actions">
          <Button variant="default" onClick={() => setOpen(false)}>{WORDS.helpClose}</Button>
        </div>
      </Modal>
    </>
  )
}
