import { Burger } from '@mantine/core'
import { Outlet, useMatchRoute } from '@tanstack/react-router'

import './shell.css'
import { AcknowledgeNotices } from '../dashboard/Acknowledgement'
import { AcknowledgeProvider } from '../dashboard/AcknowledgeProvider'
import { ExportFollowProvider } from '../dashboard/ExportFollowProvider'
import { ValidationNotices } from '../organisms/ValidationNotices'
import { ValidationTasksProvider } from '../organisms/ValidationTasksProvider'
import { WatchProvider } from '../organisms/WatchProvider'
import { WatchNotices } from '../organisms/WatchStar'
import { ReportHost } from '../report/ReportHost'
import { NoticeRegion } from '../run/NoticeRegion'
import { OfflineProvider } from '../run/OfflineProvider'
import { OfflineNotices, OfflineSwitch } from '../run/OfflineSwitch'
import { RunControl } from '../run/RunControl'
import { RunControlProvider } from '../run/RunControlProvider'
import { ConnectionNotice } from './ConnectionNotice'
import { HeaderStatus } from './HeaderStatus'
import { useKeepFocus } from './keepFocus'
import { Navigation } from './Navigation'
import { ReadinessBadge } from './ReadinessBadge'
import { RunStateBadge } from './RunStateBadge'
import { SampleSelect } from './SampleSelect'
import { ShellThroughput } from './ThroughputTile'
import { ThemeToggle } from './ThemeToggle'
import { useNavMenu } from './useNavMenu'
import { VerdictStrip } from './VerdictStrip'
import { OWN_WORDS } from './words'
import { WatchlistTasksProvider } from '../watchlist/WatchlistTasksProvider'
import { DeploymentTasksProvider } from '../deployment/DeploymentTasksProvider'
import { PreparationTasksProvider } from '../preparation/PreparationTasksProvider'

/**
 * The frame every page sits in. The banner holds, from the top: the bar of
 * run state, the run control (Start or Stop), the offline switch, throughput
 * and controls (one row), the connection notice when the page is
 * not receiving events (directly above the strip it qualifies), the verdict
 * strip and the run details, which wrap freely on their own line. The
 * notices of the run control (RunControlProvider holds its dialogs), the
 * offline switch (OfflineProvider) and the others follow in the document but
 * are drawn over the foot of the window, so that one arriving moves no page
 * content and never covers the strip. The banner does not scroll; the
 * navigation and the page below it do, each on its own. The Pathogen Report dialog is held
 * here for every page (ReportHost), so the URL that names it opens it on any
 * page and after a reload. The export the Dashboard's Export Results
 * dialog follows is held here too (ExportFollowProvider), so leaving the
 * Dashboard does not lose it, and so are the Watchlist page's jobs
 * (WatchlistTasksProvider): a verification or an import outlives leaving
 * that page, and the Preparation page's (PreparationTasksProvider) and the
 * Deployment page's (DeploymentTasksProvider), and the Organisms page's
 * on-demand validation (ValidationTasksProvider), which the banner states
 * while its dialog does not. WatchProvider holds the request of a star on
 * that page and its answer, a notice. AcknowledgeProvider holds the
 * acknowledgement of an alert for the cards and the report dialog, around
 * both; its answer is a notice of the page, or of the dialog while it is
 * open. In a narrow window the navigation is closed behind a button in the
 * top bar (useNavMenu). A control that waited for its request gets the focus back
 * (useKeepFocus).
 */
export function AppShell() {
  useKeepFocus()
  const onDashboard = useMatchRoute()({ to: '/' }) !== false
  const menu = useNavMenu()
  return (
    <AcknowledgeProvider>
    <ReportHost>
      <RunControlProvider>
        <OfflineProvider>
        <ExportFollowProvider>
        <WatchlistTasksProvider>
        <PreparationTasksProvider>
        <DeploymentTasksProvider>
        <ValidationTasksProvider>
        <WatchProvider>
        <div className="nm-shell" onKeyDown={menu.onKeyDown}>
          <header className="nm-banner">
            <div className="nm-topbar">
              <Burger
                ref={menu.button}
                className="nm-burger"
                size="sm"
                opened={menu.open}
                onClick={menu.toggle}
                aria-label={OWN_WORDS.pagesMenu}
                aria-expanded={menu.open}
                aria-controls={menu.id}
              />
              <span className="nm-title">Nanometa Live</span>
              <RunStateBadge />
              <RunControl />
              <OfflineSwitch />
              <ShellThroughput />
              <span className="nm-spacer" />
              <ReadinessBadge />
              <SampleSelect />
              <ThemeToggle />
              <a href="/" className="nm-topbar-link">Current interface</a>
            </div>
            <ConnectionNotice />
            <VerdictStrip acknowledged={!onDashboard} />
            <HeaderStatus />
            {/* Over the page, not in the header's flow: a notice that arrives
                moves nothing under the pointer (shell.css). */}
            <div className="nm-notice-stack">
              <NoticeRegion />
              <OfflineNotices />
              <AcknowledgeNotices place="page" />
              <ValidationNotices />
              <WatchNotices />
            </div>
          </header>
          <div className="nm-body" data-nav-open={menu.open || undefined}>
            <Navigation id={menu.id} onClick={menu.onNavClick} />
            <main className="nm-main">
              <Outlet />
            </main>
          </div>
        </div>
        </WatchProvider>
        </ValidationTasksProvider>
        </DeploymentTasksProvider>
        </PreparationTasksProvider>
        </WatchlistTasksProvider>
        </ExportFollowProvider>
        </OfflineProvider>
      </RunControlProvider>
    </ReportHost>
    </AcknowledgeProvider>
  )
}
