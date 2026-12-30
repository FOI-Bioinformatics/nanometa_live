import { useConnection } from '../api/connection'
import { useDashboard, useRunStatus } from '../api/queries'
import { elapsedLabel } from '../components/duration'
import { ServerNow } from '../components/serverClock'
import { StaleMark } from '../components/StateFrame'
import { useSelectedSample } from '../shell/useSelectedSample'
import { toneStyle } from '../theme/tone'
import { WORDS } from './words'

/**
 * The waiting-for-first-batch banner: shown when the API sends its sentence
 * (`view.waiting`) and until the server clock reaches `until` (the view's
 * `waiting_until`, the same cut-off decided in Python), so it goes at the
 * cut-off with no new response. With the run's start it states the time
 * since then as the current interface does ("elapsed: 1m 05s"). It is
 * information, not a verdict, so it is in the info tone.
 */
export function WaitingBanner({ sentence, receivedAt = null, until = null, startedAt = null, serverNow = null }: {
  sentence: string | null
  receivedAt?: number | null
  until?: number | null
  startedAt?: number | null
  serverNow?: number | null
}) {
  if (!sentence) return null
  if (until !== null && serverNow !== null && serverNow >= until) return null
  const elapsed = startedAt !== null && serverNow !== null ? WORDS.elapsed(elapsedLabel(serverNow - startedAt)) : null
  const t = toneStyle('info')
  // The "Not current" mark and the elapsed time sit outside the live region,
  // so that a lost connection does not announce the banner again (the
  // connection notice announces the loss) and the clock is not read out
  // every second.
  return (
    <div className="nm-waiting" data-tone="info" style={{ background: t.bg, color: t.fg, borderColor: t.border }}>
      {receivedAt !== null ? <StaleMark receivedAt={receivedAt} /> : null}
      <div role="status" className="nm-waiting-text" data-tone="info">
        <strong>{sentence}</strong>
        <p className="nm-waiting-detail">{WORDS.waitingDetail}</p>
      </div>
      {elapsed !== null ? <p className="nm-waiting-elapsed">{elapsed}</p> : null}
    </div>
  )
}

/**
 * The banner on the Dashboard, from the same query as the figures. Its
 * loading and error states are the figures' (they share one request); a
 * sentence from an answer that is not current carries the "Not current" mark.
 */
export function DashboardWaiting() {
  const [sample] = useSelectedSample()
  const query = useDashboard(sample ?? undefined)
  const run = useRunStatus()
  const connection = useConnection()
  if (query.data === undefined) return null
  const stale = connection === 'lost' || query.isError
  const { waiting, waiting_until } = query.data.view
  if (!waiting) return null
  return (
    <ServerNow>
      {(now) => (
        <WaitingBanner
          sentence={waiting}
          receivedAt={stale ? query.dataUpdatedAt : null}
          until={waiting_until}
          startedAt={run.data?.run.started_at ?? null}
          serverNow={now}
        />
      )}
    </ServerNow>
  )
}
