import { POLL_INTERVAL_MS, useConnection } from '../api/connection'
import { toneStyle } from '../theme/tone'

const LOST = 'Connection to the server lost'
const POLLING = `Refreshing every ${POLL_INTERVAL_MS / 1000} s`

/**
 * Says how the page is kept current when it is not receiving events. The
 * status region is always present, so a change of state is announced.
 */
export function ConnectionNotice() {
  const connection = useConnection()
  if (connection === 'live') return <div role="status" className="nm-notice-region" />
  const lost = connection === 'lost'
  // Lost is a caution: what is on screen may be out of date. Polling is neutral.
  const t = toneStyle(lost ? 'caution' : 'neutral')
  return (
    <div role="status" className="nm-notice-region">
      <div className="nm-notice" style={{ background: t.bg, color: t.fg, borderColor: t.border }}>
        <t.Icon size={16} aria-hidden="true" />
        <span>{lost ? LOST : POLLING}</span>
      </div>
    </div>
  )
}
