import { VisuallyHidden } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useId, useMemo } from 'react'

import { ApiError, type OrganismsResponse } from '../api/client'
import { useOrganisms, useSamples } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { useSelectedSample } from '../shell/useSelectedSample'
import { ExportMenu } from './ExportMenu'
import { selectRows } from './filter'
import { FreshnessRow } from './FreshnessRow'
import { HelpCard } from './HelpCard'
import { OrganismFilters } from './OrganismFilters'
import { OrganismNotes, OrganismSummary } from './OrganismSummary'
import { OrganismTable } from './OrganismTable'
import { TopOrganisms } from './TopOrganisms'
import { OrganismValidation } from './ValidateDialog'
import { useOrganismFilters } from './useOrganismFilters'
import { WatchedBanner } from './WatchedBanner'
import { WatchedSection } from './WatchedSection'
import { OWN_WORDS, WORDS } from './words'
import './organisms.css'

/**
 * The Organisms page of the selected sample. The sample is the root search
 * parameter; the filters (`ranks`, `min`, `top`) are applied here to the rows
 * the response holds, so a change of filter makes no request. The sections
 * follow the order of the current interface, with the view's notes first
 * and the help card last. A card's Details opens the Pathogen Report (the
 * shell holds the dialog), its Validate the validation dialog, which is this
 * page's (OrganismValidation); the validation itself is the shell's.
 */
export function OrganismsPage() {
  const [sample] = useSelectedSample()
  const query = useOrganisms(sample ?? undefined)
  const error = query.error
  const unknown = query.data === undefined && error instanceof ApiError && error.status === 404
  return (
    <div className="nm-org-page">
      <VisuallyHidden><h1>Organisms</h1></VisuallyHidden>
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <QueryFrame query={query} errorText="The organisms could not be loaded.">
          {(data, stale) => <OrganismsLoaded data={data} sample={sample} stale={stale} />}
        </QueryFrame>
      )}
      <OrganismValidation />
    </div>
  )
}

export function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-org-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      <Link to="/organisms" search={(prev) => ({ ...prev, sample: undefined })}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

export function OrganismsLoaded({ data, sample, stale }: { data: OrganismsResponse; sample: string | null; stale: Stale }) {
  const { view, filters } = data
  const { values } = useOrganismFilters(filters)
  const samples = useSamples()
  const selected = useMemo(() => selectRows(view.rows, values), [view.rows, values])
  const ok = view.state === 'ok'
  const resultsId = useId()
  return (
    <div className="nm-org-sections">
      <OrganismNotes notes={view.notes} />
      <WatchedBanner banner={view.watched_banner} />
      {samples.data !== undefined ? (
        <FreshnessRow samples={samples.data.samples} serverTime={samples.data.server_time} receivedAt={samples.dataUpdatedAt} />
      ) : null}
      <OrganismSummary view={view} mostAbundant={selected[0] ?? null} withNotes={false} />
      <section aria-labelledby={resultsId} className="nm-org-results">
        <div className="nm-org-heading-row">
          <h2 id={resultsId} className="nm-org-heading">{WORDS.organismResults}</h2>
          {ok ? <span className="nm-org-count-badge">{selected.length}</span> : null}
          <ExportMenu view={view} filters={filters} values={values} sample={sample} selectedCount={selected.length} stale={stale} />
        </div>
        <WatchedSection view={view} filters={filters} />
        <TopOrganisms view={view} filters={filters} selected={selected} />
      </section>
      {ok ? <OrganismFilters filters={filters} /> : null}
      {ok ? <OrganismTable rows={selected} view={view} /> : null}
      <HelpCard validationLegend={filters.validation_legend} />
    </div>
  )
}
