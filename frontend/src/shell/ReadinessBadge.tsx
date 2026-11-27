import { Popover, Text, Title, UnstyledButton } from '@mantine/core'

import type { ReadinessResponse } from '../api/client'
import { useReadiness } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { toneStyle } from '../theme/tone'
import { NOT_CURRENT } from './texts'

type Severity = ReadinessResponse['checks'][number]['severity']

// Every word the badge writes from a field, each from the field named.
const WORDS = {
  notChecked: 'Not checked',       // checked: false
  ready: 'Ready',                  // checked: true, ready: true
  notReady: 'Not ready',           // checked: true, ready: false
  checkFailed: 'The readiness check could not be completed',   // error set
  allPassed: (n: number) => `All ${n} checks passed.`,         // checks all passed
  nothingBlocks: 'Nothing blocks Start.',                      // blocks_start: []
}
const SEVERITY: Record<Severity, string> = { critical: 'Critical', warning: 'Warning', info: 'Info' }  // checks[].severity

function word(r: ReadinessResponse): string {
  if (!r.checked) return WORDS.notChecked
  return r.ready ? WORDS.ready : WORDS.notReady
}

// What blocks Start comes first: it is what an operator acts on.
function Panel({ r }: { r: ReadinessResponse }) {
  const failed = r.checks.filter((c) => !c.passed)
  return (
    <div className="nm-panel">
      {r.error !== null && r.error !== undefined ? (
        <section>
          <Title order={3}>{WORDS.checkFailed}</Title>
          <Text size="sm" className="nm-wrap">{r.error}</Text>
        </section>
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
      <Text size="sm" c="var(--nm-text-muted)">
        This panel is read-only: checks are run from the current interface.
      </Text>
    </div>
  )
}

/** Ready, Not ready or Not checked, with a panel of what failed and what blocks Start. */
export function ReadinessBadge() {
  const query = useReadiness()
  return (
    <QueryFrame query={query} inline errorText="Readiness unavailable" staleText={NOT_CURRENT}>
      {(r) => {
        // Ready is neutral (green is reserved for an earned ALL CLEAR); not
        // ready and not checked are cautions.
        const t = toneStyle(r.checked && r.ready ? 'neutral' : 'caution')
        return (
          <Popover position="bottom-end" width={440} shadow="md" trapFocus returnFocus withArrow={false}>
            <Popover.Target>
              <UnstyledButton
                className="nm-badge nm-badge-button"
                style={{ background: t.bg, color: t.fg, borderColor: t.border }}
              >
                <t.Icon size={14} aria-hidden="true" />
                <span className="nm-badge-label">Readiness</span>{' '}
                <span>{word(r)}</span>
                {r.summary.total > 0 ? (
                  <>
                    {' '}
                    <span className="nm-count">{r.summary.passed}/{r.summary.total}</span>
                  </>
                ) : null}
              </UnstyledButton>
            </Popover.Target>
            <Popover.Dropdown>
              <Panel r={r} />
            </Popover.Dropdown>
          </Popover>
        )
      }}
    </QueryFrame>
  )
}
