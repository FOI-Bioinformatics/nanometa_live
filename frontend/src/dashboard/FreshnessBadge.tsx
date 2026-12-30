import { VisuallyHidden } from '@mantine/core'

import { useDashboard } from '../api/queries'
import { useConnection } from '../api/connection'
import { ageBand, ageLabel, type AgeBand } from '../components/age'
import { moment } from '../components/format'
import { ServerNow } from '../components/serverClock'
import { StaleMark } from '../components/StateFrame'
import { useSelectedSample } from '../shell/useSelectedSample'
import { TILE_ICONS, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

const BAND_WORD: Record<AgeBand, string> = {
  fresh: OWN_WORDS.bandFresh,
  ageing: OWN_WORDS.bandAgeing,
  old: OWN_WORDS.bandOld,
  unknown: OWN_WORDS.bandUnknown,
}

/**
 * When the newest result file was written: "Updated: HH:MM:SS" (this
 * computer's local time of `data_changed_at`, with the date unless it is
 * today's by the server's clock) and how long ago, by the shared
 * age rule (components/age.ts) on the server's clock. An ageing or old band
 * is a caution with its icon; nothing here is green or red. Without a time it reads "No data yet".
 */
export function FreshnessBadge({ changedAt, serverNow }: { changedAt: number | null; serverNow: number | null }) {
  const ClockIcon = TILE_ICONS.updated
  if (changedAt === null) {
    return (
      <span data-freshness="" data-tone="neutral" className="nm-freshness">
        <ClockIcon size={14} aria-hidden="true" />
        {WORDS.noDataYet}
      </span>
    )
  }
  const age = serverNow === null ? null : serverNow - changedAt
  const band = ageBand(age)
  const caution = band === 'ageing' || band === 'old'
  const t = toneStyle(caution ? 'caution' : 'neutral')
  const label = ageLabel(age)
  return (
    <span
      data-freshness=""
      data-tone={caution ? 'caution' : 'neutral'}
      className="nm-freshness"
      role="group"
      aria-label={OWN_WORDS.freshnessName}
    >
      {caution ? <t.Icon size={14} aria-hidden="true" style={{ color: t.fg }} /> : <ClockIcon size={14} aria-hidden="true" />}
      <span>{WORDS.updated(moment(changedAt * 1000, (serverNow ?? 0) * 1000))}</span>
      <span
        className="nm-freshness-age"
        data-band={band}
        style={caution ? { background: t.bg, color: t.fg, borderColor: t.border } : undefined}
      >
        {label}
      </span>
      <VisuallyHidden>{BAND_WORD[band]}</VisuallyHidden>
    </span>
  )
}

/** The badge with the server clock: on a tick only the badge is drawn again. */
export function LiveFreshnessBadge({ changedAt }: { changedAt: number | null }) {
  return <ServerNow>{(now) => <FreshnessBadge changedAt={changedAt} serverNow={now} />}</ServerNow>
}

/** The badge on the Dashboard, from the figures' query and the server clock. */
export function DashboardFreshness() {
  const [sample] = useSelectedSample()
  const query = useDashboard(sample ?? undefined)
  const connection = useConnection()
  if (query.data === undefined) return null
  const stale = connection === 'lost' || query.isError
  return (
    <div className="nm-freshness-row">
      {stale ? <StaleMark receivedAt={query.dataUpdatedAt} mark="compact" /> : null}
      <LiveFreshnessBadge changedAt={query.data.view.data_changed_at} />
    </div>
  )
}
