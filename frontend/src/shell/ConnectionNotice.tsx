import { POLL_INTERVAL_MS, useConnection, useLastContact } from '../api/connection'
import { clock } from '../components/format'
import { toneStyle } from '../theme/tone'

const POLLING = `Refreshing every ${POLL_INTERVAL_MS / 1000} s`

function lostText(lastContact: number | null): string {
  return lastContact === null
    ? 'Connection to the server lost. No contact with the server yet.'
    : `Connection to the server lost. Last contact at ${clock(lastContact)}.`
}

/**
 * Says how the page is kept current when it is not receiving events. When the
 * connection is lost it is the one prominent statement of it, with the time
 * of the last contact with the server (local 24-hour). That is not the age of
 * what is shown: each part not current carries its own mark with the time
 * its data was received. The status region is always present, so a change of
 * state is announced.
 */
export function ConnectionNotice() {
  const connection = useConnection()
  const lastContact = useLastContact()
  if (connection === 'live') return <div role="status" className="nm-notice-region" />
  const lost = connection === 'lost'
  // Lost is a caution: what is on screen may be out of date. Polling is neutral.
  const t = toneStyle(lost ? 'caution' : 'neutral')
  return (
    <div role="status" className="nm-notice-region">
      <div className={`nm-notice${lost ? ' nm-notice-lost' : ''}`} style={{ background: t.bg, color: t.fg, borderColor: t.border }}>
        <t.Icon size={lost ? 20 : 16} aria-hidden="true" />
        <span>{lost ? lostText(lastContact) : POLLING}</span>
      </div>
    </div>
  )
}
