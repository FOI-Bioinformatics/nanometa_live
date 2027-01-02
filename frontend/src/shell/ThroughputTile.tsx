import type { RunStatusResponse } from '../api/client'
import { useRunStatus } from '../api/queries'
import { stallAge } from '../components/duration'
import { QueryFrame } from '../components/QueryFrame'
import { ServerNow } from '../components/serverClock'
import { throughputStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Throughput = RunStatusResponse['throughput']

/**
 * The throughput tile: the state as sent (idle, normal, stalled) and its
 * texts as sent. A stall is a caution, the other two are plain. A stalled
 * tile ages its "last data" itself from `last_data_at` with Python's
 * stall-age rule (format_age_seconds, reproduced in components/duration.ts)
 * on the server's clock, so it keeps counting while no new status arrives
 * and reads as the API's `text` at the moment the server wrote it; without
 * the server's clock it shows the age as sent.
 */
export function ThroughputTile({ throughput: t, serverNow }: { throughput: Throughput; serverNow: number | null }) {
  const s = throughputStyle(t.state)
  let body
  if (t.state === 'stalled') {
    const aged = serverNow !== null && t.last_data_at !== null
    body = aged ? (
      <>
        <strong>{WORDS.throughputStalled}</strong>{' '}
        <span>{t.reads_text}</span>{' '}
        <span>{WORDS.lastData(stallAge(serverNow - (t.last_data_at as number)))}</span>
      </>
    ) : <strong>{t.text}</strong>
  } else {
    body = (
      <>
        <span className={t.state === 'normal' ? 'nm-throughput-rate' : undefined}>{t.reads_text}</span>{' '}
        <span className="nm-throughput-files">{t.files_text}</span>
      </>
    )
  }
  return (
    <span
      role="group"
      aria-label={OWN_WORDS.throughput}
      className="nm-throughput"
      data-throughput={t.state}
      data-tone={s.tone}
      style={{ color: t.state === 'idle' ? 'var(--nm-text-muted)' : s.fg }}
    >
      <s.Icon size={16} aria-hidden="true" />
      {body}
    </span>
  )
}

/** The tile in the top bar, from the run status; only a stall has an age, so only it follows the clock. */
export function ShellThroughput() {
  const query = useRunStatus()
  return (
    <QueryFrame query={query} inline retry={false} errorText={OWN_WORDS.throughputError} staleMark="compact">
      {({ throughput }) => (throughput.state === 'stalled'
        ? <ServerNow>{(now) => <ThroughputTile throughput={throughput} serverNow={now} />}</ServerNow>
        : <ThroughputTile throughput={throughput} serverNow={null} />)}
    </QueryFrame>
  )
}
