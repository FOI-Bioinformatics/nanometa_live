import type { Icon } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import { ApiError, type DashboardResponse } from '../api/client'
import { useDashboard } from '../api/queries'
import { Count } from '../components/Count'
import { QueryFrame } from '../components/QueryFrame'
import { useSelectedSample } from '../shell/useSelectedSample'
import { dashboardStateStyle, TILE_ICONS } from '../theme/tone'
import { QualityCard } from './QualityCard'
import { DashboardRunTime } from './RunTimeTile'
import { OWN_WORDS, WORDS } from './words'

type View = DashboardResponse['view']

/** One figure: its icon, the number sent (or "--" when it was not measured) and its label. */
export function Tile({ icon: TileIcon, label, value }: { icon: Icon; label: string; value: number | null }) {
  return (
    <div className="nm-tile">
      <TileIcon size={28} aria-hidden="true" className="nm-tile-icon" />
      <p className="nm-tile-value">{value === null ? WORDS.noValue : <Count value={value} />}</p>
      <p className="nm-tile-label">{label}</p>
    </div>
  )
}

/** The state of a view that holds no figures: its title and message as sent. */
function StateLine({ view }: { view: View }) {
  if (view.state === 'ok') return null
  const s = dashboardStateStyle(view.state)
  return (
    <div
      className="nm-tiles-state"
      data-dashboard-state={view.state}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" />
      <div>
        {view.title ? <strong>{view.title}</strong> : null}
        {view.message ? <p className="nm-tiles-message">{view.message}</p> : null}
      </div>
    </div>
  )
}

/**
 * The Dashboard's figures, in the order of the current interface:
 * Sequences Analyzed, the Sample Quality card and Organisms Found, then
 * `children` (the Run Time figure, from its own query). A count is
 * shown as the number the API sent; a count the API sends as null (any state
 * but "ok") is "--", never 0, and the state's title and message are shown
 * below the figures.
 */
export function Tiles({ view, children }: { view: View; children?: ReactNode }) {
  return (
    <div className="nm-tiles-block">
      <div className="nm-tiles">
        <Tile icon={TILE_ICONS.sequences} label={WORDS.sequencesAnalyzed} value={view.sequences_analysed} />
        <QualityCard quality={view.quality} />
        <Tile icon={TILE_ICONS.organisms} label={WORDS.organismsFound} value={view.organisms_found} />
        {children}
      </div>
      <StateLine view={view} />
    </div>
  )
}

/** The server's sentence for a sample it does not hold, else the page's own. */
function dashboardErrorText(error: unknown): string {
  return error instanceof ApiError && error.detail ? error.detail : OWN_WORDS.tilesError
}

/** The figures of the selected sample (All Samples when none is), from GET /dashboard. */
export function DashboardTiles(): ReactNode {
  const [sample] = useSelectedSample()
  const query = useDashboard(sample ?? undefined)
  return (
    <section aria-label={OWN_WORDS.figures} className="nm-section">
      <QueryFrame query={query} errorText={dashboardErrorText(query.error)}>
        {({ view }) => <Tiles view={view}><DashboardRunTime /></Tiles>}
      </QueryFrame>
    </section>
  )
}
