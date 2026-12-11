import { IconAlertOctagon } from '@tabler/icons-react'
import { useId } from 'react'

import type { AlertsResponse } from '../api/client'
import { useAlerts } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, type Stale } from '../components/StateFrame'
import { toneStyle } from '../theme/tone'
import { AlertCard } from './AlertCard'
import { cardKeys } from './cardKeys'
import { OWN_WORDS, WORDS } from './words'

type Panel = AlertsResponse['panel']

/**
 * One card per watched organism above its alert threshold, laid out as the
 * current interface lays them out: the total heading above more than one
 * hit, the critical and high cards in the order sent, the row stating what
 * the display cap hid, then the watched-tier cards under "Watched Species
 * (N)". A current empty panel without an error renders nothing: the banner
 * states why there is nothing (a measured negative, too few reads, no
 * watchlist, an unreadable folder). One that is not current renders the
 * section heading and the "Not current" mark with the time it was received,
 * and nothing about what it held: a detection may have arrived since. An
 * error is shown as sent, in the caution tone, with or without cards.
 * `resultsDir` is the folder of the answer that held the panel (AlertCard).
 */
export function AlertPanel({ panel, resultsDir, stale = null }: { panel: Panel; resultsDir?: string; stale?: Stale }) {
  const headingId = useId()
  const watchedId = useId()
  if (panel.cards.length === 0 && panel.error === null && stale === null) return null
  const keyOf = cardKeys(panel.cards)
  const top = panel.cards.filter((c) => c.tier !== 'watched')
  const watched = panel.cards.filter((c) => c.tier === 'watched')
  const danger = toneStyle('danger')
  const caution = toneStyle('caution')
  return (
    <section aria-labelledby={headingId} className="nm-section nm-alerts">
      <h2 id={headingId} className="nm-section-heading">{OWN_WORDS.alerts}</h2>
      {stale !== null ? <div><StaleMark receivedAt={stale.receivedAt} /></div> : null}
      {panel.error !== null ? <PanelError text={panel.error} /> : null}
      {panel.total > 1 ? (
        <h3 className="nm-alerts-total" style={{ color: danger.fg }}>
          <IconAlertOctagon size={18} aria-hidden="true" />
          {WORDS.total(panel.total)}
        </h3>
      ) : null}
      {top.length > 0 ? (
        <ul className="nm-cards">
          {top.map((c) => (
            // Under the total heading (h3) when there is one, else under the section's h2.
            <AlertCard key={keyOf.get(c)} card={c} resultsDir={resultsDir} headingLevel={panel.total > 1 ? 4 : 3} />
          ))}
        </ul>
      ) : null}
      {panel.overflow_count > 0 ? (
        <p
          data-testid="alert-overflow"
          className="nm-boxed"
          style={{ background: caution.bg, color: caution.fg, borderColor: caution.border }}
        >
          {WORDS.overflow(panel.overflow_count, panel.overflow_names)}
        </p>
      ) : null}
      {watched.length > 0 ? (
        <div role="group" aria-labelledby={watchedId}>
          <h3 id={watchedId} className="nm-alerts-group">{WORDS.watchedGroup(panel.watched_count)}</h3>
          <ul className="nm-cards">
            {watched.map((c) => <AlertCard key={keyOf.get(c)} card={c} resultsDir={resultsDir} headingLevel={4} />)}
          </ul>
        </div>
      ) : null}
    </section>
  )
}

function PanelError({ text }: { text: string }) {
  const { Icon, word, bg, border, fg } = toneStyle('caution')
  return (
    <div
      data-testid="alert-panel-error"
      data-tone="caution"
      className="nm-boxed nm-alerts-error"
      style={{ background: bg, color: fg, borderColor: border }}
    >
      <Icon size={18} aria-hidden="true" />
      <div>
        <strong>{word}</strong>{' '}
        <span>{text}</span>
        <div>{OWN_WORDS.panelErrorNote}</div>
      </div>
    </div>
  )
}

/** The alert panel on the Dashboard, from the alerts query. */
export function DashboardAlerts() {
  const query = useAlerts()
  return (
    <QueryFrame query={query} marksStale errorText={OWN_WORDS.alertsError}>
      {(d, stale) => <AlertPanel panel={d.panel} resultsDir={d.results_dir} stale={stale} />}
    </QueryFrame>
  )
}
