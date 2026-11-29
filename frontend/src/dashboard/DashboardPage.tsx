import './dashboard.css'

import { VisuallyHidden } from '@mantine/core'

import { DashboardAlerts } from './AlertPanel'
import { DashboardFreshness } from './FreshnessBadge'
import { DashboardNotices } from './NoticeList'
import { DashboardSamples } from './SampleList'
import { DashboardSampleTable } from './SampleTable'
import { DashboardTiles } from './Tiles'
import { DashboardVerdict } from './VerdictBanner'
import { DashboardWaiting } from './WaitingBanner'
import { OWN_WORDS } from './words'

/**
 * The Dashboard, in the order of the current interface: the verdict for all
 * samples, the waiting-for-first-batch banner, the alert panel, when the
 * results last changed, the figures (Sequences Analyzed, Sample Quality,
 * Organisms Found), the sample table and the general alerts; then the
 * sample list. The banner and the panel describe every sample and do not
 * change with the selection; the figures follow the selected sample, which
 * the sample table, the sample list and the selector in the top bar write.
 * The run time, the help, export and refresh controls are in the current
 * interface, reached by a full page load of /.
 */
export function DashboardPage() {
  return (
    <div className="nm-dashboard">
      <VisuallyHidden><h1>{OWN_WORDS.page}</h1></VisuallyHidden>
      <DashboardVerdict />
      <DashboardWaiting />
      <DashboardAlerts />
      <DashboardFreshness />
      <DashboardTiles />
      <DashboardSampleTable />
      <DashboardNotices />
      <DashboardSamples />
      <p className="nm-foot">
        {OWN_WORDS.footLead} <a href="/">{OWN_WORDS.footLink}</a>.
      </p>
    </div>
  )
}
