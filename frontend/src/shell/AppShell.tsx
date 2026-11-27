import { Outlet } from '@tanstack/react-router'

import './shell.css'
import { ConnectionNotice } from './ConnectionNotice'
import { HeaderStatus } from './HeaderStatus'
import { Navigation } from './Navigation'
import { ReadinessBadge } from './ReadinessBadge'
import { RunStateBadge } from './RunStateBadge'
import { SampleSelect } from './SampleSelect'
import { ThemeToggle } from './ThemeToggle'
import { VerdictStrip } from './VerdictStrip'

/**
 * The frame every page sits in. The banner holds, from the top: the bar of
 * run state and controls (one row), the verdict strip, the connection notice
 * when the page is not receiving events, and the run details, which wrap
 * freely on their own line. The banner does not scroll; the navigation and
 * the page below it do, each on its own.
 */
export function AppShell() {
  return (
    <div className="nm-shell">
      <header className="nm-banner">
        <div className="nm-topbar">
          <span className="nm-title">Nanometa Live</span>
          <RunStateBadge />
          <span className="nm-spacer" />
          <ReadinessBadge />
          <SampleSelect />
          <ThemeToggle />
          <a href="/" className="nm-topbar-link">Current interface</a>
        </div>
        <VerdictStrip />
        <ConnectionNotice />
        <HeaderStatus />
      </header>
      <div className="nm-body">
        <Navigation />
        <main className="nm-main">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
