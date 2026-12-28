// The Organisms page and each of its components as catalogue entries need the
// page's own wiring (the query, the filters of the URL, the rows they select),
// so each is drawn by a part that reads the same query as the page and hands
// its component what the page hands it. The page is drawn without its
// visually hidden h1: the catalogue's own page owns the one h1.

import { useMemo, type ReactNode } from 'react'

import { ApiError, type OrganismsResponse } from '../api/client'
import { useOrganisms, useSamples } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { selectRows } from '../organisms/filter'
import { FreshnessRow } from '../organisms/FreshnessRow'
import { OrganismsLoaded, UnknownSample } from '../organisms/OrganismsPage'
import { useOrganismFilters } from '../organisms/useOrganismFilters'

/** What the page holds for its components once a response is in hand. */
export interface Wiring {
  data: OrganismsResponse
  stale: Stale
  selected: OrganismsResponse['view']['rows']
  values: ReturnType<typeof useOrganismFilters>['values']
}

const ERROR_TEXT = 'The organisms could not be loaded.'

function Wired({ data, stale, draw }: { data: OrganismsResponse; stale: Stale; draw: (w: Wiring) => ReactNode }) {
  const { values } = useOrganismFilters(data.filters)
  const selected = useMemo(() => selectRows(data.view.rows, values), [data.view.rows, values])
  return <>{draw({ data, stale, selected, values })}</>
}

/** One component of the page, in the states of the page's own query (All Samples). */
export function OrganismPart({ draw }: { draw: (w: Wiring) => ReactNode }) {
  const query = useOrganisms(undefined)
  return (
    <QueryFrame query={query} errorText={ERROR_TEXT}>
      {(data, stale) => <Wired data={data} stale={stale} draw={draw} />}
    </QueryFrame>
  )
}

/** The page's sections (OrganismsLoaded) in the page's frame, with its unknown-sample state. */
export function OrganismsPageBody() {
  const query = useOrganisms(undefined)
  const error = query.error
  const unknown = query.data === undefined && error instanceof ApiError && error.status === 404
  return (
    <div className="nm-org-page">
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <QueryFrame query={query} errorText={ERROR_TEXT}>
          {(data, stale) => <OrganismsLoaded data={data} sample={null} stale={stale} />}
        </QueryFrame>
      )}
    </div>
  )
}

/** The age row reads the sample list as well as the view, as the page does. */
export function FreshnessPart() {
  const samples = useSamples()
  const query = useOrganisms(undefined)
  return (
    <QueryFrame query={query} errorText={ERROR_TEXT}>
      {() => (samples.data !== undefined
        ? <FreshnessRow samples={samples.data.samples} serverTime={samples.data.server_time} receivedAt={samples.dataUpdatedAt} />
        : null)}
    </QueryFrame>
  )
}
