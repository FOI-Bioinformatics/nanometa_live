import { useDashboard } from '../api/queries'
import { StaleMark } from '../components/StateFrame'
import { useConnection } from '../api/connection'
import { useSelectedSample } from '../shell/useSelectedSample'
import { toneStyle } from '../theme/tone'
import { WORDS } from './words'

/**
 * The waiting-for-first-batch banner: shown exactly when the API sends its
 * sentence (`view.waiting`), with the current interface's second line. It is
 * information, not a verdict, so it is in the info tone. Nothing is shown
 * when the API sends none.
 */
export function WaitingBanner({ sentence, receivedAt = null }: { sentence: string | null; receivedAt?: number | null }) {
  if (!sentence) return null
  const t = toneStyle('info')
  // The "Not current" mark sits outside the live region, so that a lost
  // connection does not announce the banner again (the connection notice
  // announces the loss).
  return (
    <div className="nm-waiting" data-tone="info" style={{ background: t.bg, color: t.fg, borderColor: t.border }}>
      {receivedAt !== null ? <StaleMark receivedAt={receivedAt} /> : null}
      <div role="status" className="nm-waiting-text" data-tone="info">
        <strong>{sentence}</strong>
        <p className="nm-waiting-detail">{WORDS.waitingDetail}</p>
      </div>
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
  const connection = useConnection()
  if (query.data === undefined) return null
  const stale = connection === 'lost' || query.isError
  return <WaitingBanner sentence={query.data.view.waiting} receivedAt={stale ? query.dataUpdatedAt : null} />
}
