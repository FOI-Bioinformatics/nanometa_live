import { VisuallyHidden } from '@mantine/core'
import { useId } from 'react'

import type { NoticesResponse } from '../api/client'
import { useNotices } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { noticeStyle, toneStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

type Group = NoticesResponse['groups'][number]

function NoticeGroup({ group }: { group: Group }) {
  const headingId = useId()
  return (
    <div className="nm-notice-group">
      <h3 id={headingId} className="nm-notice-heading">{group.heading}</h3>
      <ul aria-labelledby={headingId} className="nm-notice-items">
        {group.notices.map((n) => {
          const s = noticeStyle(n.kind, n.level)
          return (
            <li
              // A notice appears once in the list (NoticesResponse), so its
              // level and message name it across refetches.
              key={`${n.level}|${n.message}`}
              className="nm-notice"
              data-kind={n.kind}
              data-level={n.level}
              data-tone={s.tone}
              data-resolved={n.resolved ? '' : undefined}
              style={{ borderLeftColor: s.border }}
            >
              <s.Icon size={16} aria-hidden="true" style={{ color: s.fg }} />
              <div>
                <span className="nm-notice-message">{n.message}</span>
                <small className="nm-notice-at">{n.at_text}</small>
              </div>
            </li>
          )
        })}
      </ul>
      {group.hidden_text ? <p className="nm-notice-hidden" data-testid="notices-hidden">{group.hidden_text}</p> : null}
    </div>
  )
}

/**
 * The section title, "System Alerts", with the count sent once a list was
 * computed. The count is a badge; for assistive technology it is set in
 * parentheses, since a bare digit after the title read "System Alerts1".
 */
function NoticesHeading({ id, count }: { id?: string; count: number | null }) {
  return (
    <h2 id={id} className="nm-section-heading">
      {WORDS.systemAlerts}
      {count !== null ? (
        <>
          {' '}
          <VisuallyHidden>(</VisuallyHidden>
          <span className="nm-notice-count" data-testid="notices-count">{count}</span>
          <VisuallyHidden>)</VisuallyHidden>
        </>
      ) : null}
    </h2>
  )
}

function NoticeBody({ notices }: { notices: NoticesResponse }) {
  if (notices.computed_at === null) {
    return <p className="nm-notice-empty">{OWN_WORDS.noticesNotComputed}</p>
  }
  if (notices.groups.length === 0) {
    const t = toneStyle('neutral')
    return (
      <div className="nm-notice-empty">
        <t.Icon size={24} aria-hidden="true" />
        <strong>{WORDS.noActiveAlerts}</strong>
        <p>{WORDS.operatingNormally}</p>
      </div>
    )
  }
  return (
    <div className="nm-notices">
      {notices.groups.map((g) => <NoticeGroup key={g.kind} group={g} />)}
    </div>
  )
}

/**
 * The general alerts (the current interface's "System Alerts"): the title
 * with the count as sent, then the groups in the order sent, each with its
 * heading, its notices (icon, message and time as sent) and, for the
 * pathogen group, the sentence sent for the notices it leaves out. Colour
 * follows each notice's level and kind: red only for a critical notice about
 * a watched organism, nothing green. An answer computed empty reads as the
 * current interface's "No Active Alerts"; an answer for which no list was
 * computed says so instead, and shows no count, since nothing was checked.
 */
export function NoticeList({ notices }: { notices: NoticesResponse }) {
  return (
    <>
      <NoticesHeading count={notices.computed_at === null ? null : notices.count} />
      <NoticeBody notices={notices} />
    </>
  )
}

/** The general alerts on the Dashboard, from GET /run/notices. */
export function DashboardNotices() {
  const query = useNotices()
  const headingId = useId()
  const d = query.data
  return (
    <section aria-labelledby={headingId} className="nm-section">
      <NoticesHeading id={headingId} count={d === undefined || d.computed_at === null ? null : d.count} />
      <QueryFrame query={query} errorText={OWN_WORDS.noticesError}>
        {(data) => <NoticeBody notices={data} />}
      </QueryFrame>
    </section>
  )
}
