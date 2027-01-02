import type { RunStatusResponse } from '../api/client'
import { useRunStatus } from '../api/queries'
import { durationClock } from '../components/duration'
import { QueryFrame } from '../components/QueryFrame'
import { ServerNow } from '../components/serverClock'
import { runColor, TILE_ICONS } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Run = RunStatusResponse['run']

/**
 * The seconds the Run Time figure counts, as the current interface counts
 * them: the previous run's duration when the view adopted that run; else
 * from the start to the end once the run has ended, or to now (the server's
 * clock) while it runs; 0 without a start. Null when the time is not known.
 */
function runSeconds(run: Run, serverNow: number | null): number | null {
  if (run.from_previous_run) return run.previous_duration_s ?? null
  if (run.started_at === null || run.started_at === undefined) return 0
  const end = run.ended_at ?? serverNow
  return end === null ? null : end - run.started_at
}

/**
 * The Run Time figure: the time in Dash's HH:MM:SS (components/duration.ts),
 * the run state as sent in the colours the top bar uses (red and green kept
 * reserved), and the label. A running clock advances every second with no
 * request.
 */
export function RunTimeTile({ run, serverNow }: { run: Run; serverNow: number | null }) {
  const Icon = TILE_ICONS.updated
  const c = runColor(run.color)
  return (
    <div className="nm-tile">
      <Icon size={28} aria-hidden="true" className="nm-tile-icon" />
      <p className="nm-tile-value">{durationClock(runSeconds(run, serverNow))}</p>
      <span data-run-state className="nm-badge" style={{ background: c.bg, color: c.fg, borderColor: c.border }}>
        {run.run_state}
      </span>
      <p className="nm-tile-label">{WORDS.runTime}</p>
    </div>
  )
}

/** The figure on the Dashboard, from the run status; it follows the server clock only while its time is still counted. */
export function DashboardRunTime() {
  const query = useRunStatus()
  return (
    <QueryFrame query={query} retry={false} errorText={OWN_WORDS.runTimeError} staleMark="compact">
      {({ run }) => (runSeconds(run, null) === null
        ? <ServerNow>{(now) => <RunTimeTile run={run} serverNow={now} />}</ServerNow>
        : <RunTimeTile run={run} serverNow={null} />)}
    </QueryFrame>
  )
}
