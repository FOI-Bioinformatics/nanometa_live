import { Outlet } from '@tanstack/react-router'

import './shell.css'
import { ReportHost } from '../report/ReportHost'
import { ConnectionNotice } from './ConnectionNotice'
import { HeaderStatus } from './HeaderStatus'
import { Navigation } from './Navigation'
import { ReadinessBadge } from './ReadinessBadge'
import { RunStateBadge } from './RunStateBadge'
import { SampleSelect } from './SampleSelect'
import { ShellThroughput } from './ThroughputTile'
import { ThemeToggle } from './ThemeToggle'
import { VerdictStrip } from './VerdictStrip'

/**
 * The frame every page sits in. The banner holds, from the top: the bar of
 * run state, throughput and controls (one row), the connection notice when the page is
 * not receiving events (directly above the strip it qualifies), the verdict
 * strip, and the run details, which wrap freely on their own line. The banner does not scroll; the navigation and
 * the page below it do, each on its own. The Pathogen Report dialog is held
 * here for every page (ReportHost), so the URL that names it opens it on any
 * page and after a reload.
 */
export function AppShell() {
  return (
    <ReportHost>
      <div className="nm-shell">
        <header className="nm-banner">
          <div className="nm-topbar">
            <span className="nm-title">Nanometa Live</span>
            <RunStateBadge />
            <ShellThroughput />
            <span className="nm-spacer" />
            <ReadinessBadge />
            <SampleSelect />
            <ThemeToggle />
            <a href="/" className="nm-topbar-link">Current interface</a>
          </div>
          <ConnectionNotice />
          <VerdictStrip />
          <HeaderStatus />
        </header>
        <div className="nm-body">
          <Navigation />
          <main className="nm-main">
            <Outlet />
          </main>
        </div>
      </div>
    </ReportHost>
  )
}
