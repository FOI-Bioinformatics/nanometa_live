import { VisuallyHidden } from '@mantine/core'

import { useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { headerColor, runColor } from '../theme/tone'
import { NOT_CURRENT } from './texts'

/** The run state as sent (run.run_state), and the header status text beside its dot. */
export function RunStateBadge() {
  const query = useRunStatus()
  return (
    <QueryFrame query={query} inline retry={false} errorText="Run status unavailable" staleText={NOT_CURRENT}>
      {({ run, header }) => {
        const c = runColor(run.color)
        const fg = headerColor(header.color)
        return (
          <span className="nm-run">
            <VisuallyHidden>Run state</VisuallyHidden>
            <span
              data-run-state
              className="nm-badge"
              style={{ background: c.bg, color: c.fg, borderColor: c.border }}
            >
              {run.run_state}
            </span>
            <VisuallyHidden>Status</VisuallyHidden>
            <span className="nm-header-status">
              <span data-header-dot aria-hidden="true" className="nm-dot" style={{ background: fg }} />
              <span data-header-text style={{ color: fg }}>{header.text}</span>
            </span>
          </span>
        )
      }}
    </QueryFrame>
  )
}
