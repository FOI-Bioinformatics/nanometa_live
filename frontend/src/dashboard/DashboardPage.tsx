import './dashboard.css'

import { VisuallyHidden } from '@mantine/core'

import { DashboardAlerts } from './AlertPanel'
import { DashboardSamples } from './SampleList'
import { DashboardVerdict } from './VerdictBanner'
import { WORDS } from './words'

/**
 * The Dashboard: the verdict for all samples in full, the alert panel, and
 * the sample list. The banner and the panel describe every sample and do not
 * change with the selection, which only the sample list (and the selector in
 * the top bar) writes. The rest of the dashboard is in the current interface,
 * reached by a full page load of /.
 */
export function DashboardPage() {
  return (
    <div className="nm-dashboard">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      <DashboardVerdict />
      <DashboardAlerts />
      <DashboardSamples />
      <p className="nm-foot">
        {WORDS.footLead} <a href="/">{WORDS.footLink}</a>.
      </p>
    </div>
  )
}
