import './dashboard.css'

import { VisuallyHidden } from '@mantine/core'

import { DashboardAlerts } from './AlertPanel'
import { DashboardExport } from './ExportDialog'
import { DashboardFreshness } from './FreshnessBadge'
import { DashboardHelp } from './HelpDialog'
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
 * Organisms Found, Run Time), the sample table and the general alerts; then the
 * sample list. The banner and the panel describe every sample and do not
 * change with the selection; the figures follow the selected sample, which
 * the sample table, the sample list and the selector in the top bar write.
 * The Export Results and Help controls sit beside the freshness badge, as in
 * the current interface; the refresh control is in the current interface,
 * reached by a full page load of /. The Pathogen Report opens from an alert
 * card (the shell holds the dialog).
 */
export function DashboardPage() {
  return (
    <div className="nm-dashboard">
      <VisuallyHidden><h1>{OWN_WORDS.page}</h1></VisuallyHidden>
      <DashboardVerdict />
      <DashboardWaiting />
      <DashboardAlerts />
      <div className="nm-dashboard-tools">
        <DashboardFreshness />
        <div className="nm-dashboard-tool-buttons">
          <DashboardExport />
          <DashboardHelp />
        </div>
      </div>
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
