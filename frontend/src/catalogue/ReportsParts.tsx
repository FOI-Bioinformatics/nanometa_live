// The Reports page and each of its parts as catalogue entries: each part reads
// the page's own query and is handed what the page hands it. A part that the
// page does not draw for a view (the performance card of a batch run, the
// embedded MultiQC report when there is none) draws nothing here either.

import type { ReactNode } from 'react'

import type { ReportsResponse } from '../api/client'
import { useReports } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StateFrame } from '../components/StateFrame'

type View = NonNullable<ReportsResponse['view']>

// The parts' error sentence, as OrganismParts states its own; the page entries
// (ReportsBody) show the page's.
const ERROR_TEXT = 'The reports could not be loaded.'

/** One part of the page, in the states of the page's own query. */
export function ReportsPart({ draw }: { draw: (view: View) => ReactNode }) {
  const query = useReports()
  return (
    <div className="nm-reports">
      <QueryFrame query={query} errorText={ERROR_TEXT}>
        {(d) => (d.view === null
          ? <StateFrame state="error" errorText={d.error ?? ERROR_TEXT}>{null}</StateFrame>
          : draw(d.view))}
      </QueryFrame>
    </div>
  )
}
