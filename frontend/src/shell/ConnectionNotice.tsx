import { POLL_INTERVAL_MS, useConnection, useLastReceived } from '../api/connection'
import { toneStyle } from '../theme/tone'

const POLLING = `Refreshing every ${POLL_INTERVAL_MS / 1000} s`

const pad = (n: number) => String(n).padStart(2, '0')

/** HH:MM:SS in the browser's local time, 24-hour. */
function clock(at: number): string {
  const d = new Date(at)
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function lostText(lastReceived: number | null): string {
  return lastReceived === null
    ? 'Connection to the server lost. Nothing has been received from the server yet.'
    : `Connection to the server lost. Everything shown is as last received at ${clock(lastReceived)}.`
}

/**
 * Says how the page is kept current when it is not receiving events. When the
 * connection is lost it is the one prominent statement of it, with the time
 * of the last data received, so the components need only a short mark. The
 * status region is always present, so a change of state is announced.
 */
export function ConnectionNotice() {
  const connection = useConnection()
  const lastReceived = useLastReceived()
  if (connection === 'live') return <div role="status" className="nm-notice-region" />
  const lost = connection === 'lost'
  // Lost is a caution: what is on screen may be out of date. Polling is neutral.
  const t = toneStyle(lost ? 'caution' : 'neutral')
  return (
    <div role="status" className="nm-notice-region">
      <div className={`nm-notice${lost ? ' nm-notice-lost' : ''}`} style={{ background: t.bg, color: t.fg, borderColor: t.border }}>
        <t.Icon size={lost ? 20 : 16} aria-hidden="true" />
        <span>{lost ? lostText(lastReceived) : POLLING}</span>
      </div>
    </div>
  )
}
