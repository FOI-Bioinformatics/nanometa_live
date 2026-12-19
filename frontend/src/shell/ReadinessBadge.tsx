import { Popover, Text, Title, UnstyledButton } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import type { ReadinessResponse } from '../api/client'
import { useReadiness } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { readinessStyle } from '../theme/tone'

type Severity = ReadinessResponse['checks'][number]['severity']

// The words the panel writes from a field, each from the field named. The
// badge's own label is badge.label, decided in Python.
const WORDS = {
  allPassed: (n: number) => `All ${n} checks passed.`,         // checks all passed
  nothingBlocks: 'Nothing blocks Start.',                      // blocks_start: []
  checksAre: 'Checks are run on the',                          // before the link to the page with Check Everything
  preparation: 'Preparation page',
}
const SEVERITY: Record<Severity, string> = { critical: 'Critical', warning: 'Warning', info: 'Info' }  // checks[].severity

// Where checks are run and the note, then what blocks Start (what an operator
// acts on), then the failed checks. The panel scrolls past 70vh, so it is a
// focusable named region: a keyboard user can scroll it. Exported for the
// component catalogue, which shows it open below the badge.
export function ReadinessPanel({ r, onLeave }: { r: ReadinessResponse; onLeave?: () => void }) {
  const failed = r.checks.filter((c) => !c.passed)
  return (
    <div className="nm-panel" role="region" aria-label="Readiness details" tabIndex={0}>
      <Text size="sm" c="var(--nm-text-muted)">
        {WORDS.checksAre}{' '}
        <Link to="/preparation" search={(prev) => prev} onClick={onLeave}>{WORDS.preparation}</Link>.
      </Text>
      {r.badge.note !== null && r.badge.note !== undefined ? (
        <Text size="sm" className="nm-wrap">{r.badge.note}</Text>
      ) : null}
      <section>
        <Title order={3}>What blocks Start</Title>
        {r.blocks_start.length === 0 ? (
          <Text size="sm">{WORDS.nothingBlocks}</Text>
        ) : (
          <ul className="nm-list">
            {r.blocks_start.map((line, i) => (
              <li key={i}><Text size="sm" className="nm-wrap" span>{line}</Text></li>
            ))}
          </ul>
        )}
      </section>
      {r.checked && r.checks.length > 0 ? (
        <section>
          <Title order={3}>Failed checks</Title>
          {failed.length === 0 ? (
            <Text size="sm">{WORDS.allPassed(r.summary.total)}</Text>
          ) : (
            <ul className="nm-list">
              {failed.map((c, i) => (
                <li key={i} data-check>
                  <Text size="sm" fw={600} span>{SEVERITY[c.severity]}: {c.name}</Text>
                  <Text size="sm" className="nm-wrap">{c.message}</Text>
                </li>
              ))}
            </ul>
          )}
        </section>
      ) : null}
    </div>
  )
}

/** badge.label as sent, with a panel of the note, what blocks Start and what failed. */
export function ReadinessBadge() {
  const query = useReadiness()
  const [opened, setOpened] = useState(false)
  return (
    <QueryFrame query={query} inline errorText="Readiness unavailable" staleMark="compact">
      {(r) => {
        const t = readinessStyle(r.badge.level)
        return (
          <Popover opened={opened} onChange={setOpened} position="bottom-end" width={440} shadow="md" trapFocus returnFocus withArrow={false}>
            <Popover.Target>
              <UnstyledButton
                className="nm-badge nm-badge-button"
                style={{ background: t.bg, color: t.fg, borderColor: t.border }}
                onClick={() => setOpened((o) => !o)}
              >
                <t.Icon size={14} aria-hidden="true" />
                <span className="nm-badge-label">Readiness</span>{' '}
                <span>{r.badge.label}</span>
              </UnstyledButton>
            </Popover.Target>
            <Popover.Dropdown>
              <ReadinessPanel r={r} onLeave={() => setOpened(false)} />
            </Popover.Dropdown>
          </Popover>
        )
      }}
    </QueryFrame>
  )
}
