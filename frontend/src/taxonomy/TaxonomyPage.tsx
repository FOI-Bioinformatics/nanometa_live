import './taxonomy.css'

import { VisuallyHidden } from '@mantine/core'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback, useState } from 'react'

import { ApiError, taxonomyQuery, type TaxonomyResponse, type TaxonomySettingsText } from '../api/client'
import { useTaxonomy } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { validateTaxonomySearch } from '../router'
import { useSelectedSample } from '../shell/useSelectedSample'
import { TaxonomyChart } from './TaxonomyChart'
import { TaxonomyControls } from './TaxonomyControls'
import { TaxonomyHelp } from './TaxonomyHelp'
import { OWN_WORDS, WORDS } from './words'

type View = TaxonomyResponse['view']

export function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-tax-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      <Link to="/taxonomy" search={(prev) => ({ ...prev, sample: undefined })}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

/** The controls and the chart of one answer, in the order of the current interface. */
export function TaxonomyLoaded({ view, updating, onChange, advancedOpen, onAdvancedToggle }: {
  view: View
  updating: boolean
  onChange: (patch: TaxonomySettingsText) => void
  advancedOpen: boolean
  onAdvancedToggle: () => void
}) {
  return (
    <>
      <div data-tax-part="controls">
        <TaxonomyControls
          settings={view.settings}
          presets={view.presets}
          hint={view.min_reads_hint}
          onChange={onChange}
          updating={updating}
          advancedOpen={advancedOpen}
          onAdvancedToggle={onAdvancedToggle}
        />
      </div>
      <div data-tax-part="chart"><TaxonomyChart view={view} updating={updating} /></div>
    </>
  )
}

/**
 * The Taxonomy page of the selected sample (the root search parameter
 * `sample`; absent means All Samples) with the settings in the URL, sent as
 * their literal text. Each selection and settings text has its own query: a
 * new sample starts from the skeleton, and a settings change on the same
 * sample keeps the previous chart under an "Updating" mark until the new one
 * arrives. The controls show the settings the server applied. The page's
 * sections without its visually hidden h1.
 */
export function TaxonomyPageBody() {
  const [sample] = useSelectedSample()
  const search = useSearch({ strict: false }) as Record<string, unknown>
  const query = taxonomyQuery(validateTaxonomySearch(search))
  const answer = useTaxonomy(sample ?? undefined, query)
  const navigate = useNavigate()
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const onChange = useCallback((patch: TaxonomySettingsText) => {
    void navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, ...patch }) } as never)
  }, [navigate])
  const error = answer.error
  const unknown = answer.data === undefined && error instanceof ApiError && error.status === 404
  return (
    <>
      <div data-tax-part="heading" className="nm-tax-header">
        <h2>{WORDS.heading}</h2>
        <p className="nm-tax-muted">{WORDS.subtitle}</p>
      </div>
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <QueryFrame query={answer} errorText={OWN_WORDS.taxonomyError}>
          {(data) => (
            <TaxonomyLoaded
              view={data.view}
              updating={answer.isPlaceholderData}
              onChange={onChange}
              advancedOpen={advancedOpen}
              onAdvancedToggle={() => setAdvancedOpen((o) => !o)}
            />
          )}
        </QueryFrame>
      )}
      <div data-tax-part="help"><TaxonomyHelp view={answer.data?.view.settings.view ?? 'sankey'} /></div>
    </>
  )
}

/** The Taxonomy page: its h1 and its sections. */
export function TaxonomyPage() {
  return (
    <div className="nm-tax-page">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      <TaxonomyPageBody />
    </div>
  )
}
