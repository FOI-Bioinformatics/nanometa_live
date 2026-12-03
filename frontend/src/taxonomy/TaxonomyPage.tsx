import './taxonomy.css'

import { VisuallyHidden } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useCallback, useId, useState } from 'react'

import { ApiError, taxonomyExportUrl, taxonomyQuery, type TaxonomyResponse, type TaxonomySettingsText } from '../api/client'
import { useTaxonomy } from '../api/queries'
import { staleWords } from '../components/format'
import { QueryFrame } from '../components/QueryFrame'
import type { Stale } from '../components/StateFrame'
import { validateTaxonomySearch } from '../router'
import { useSelectedSample } from '../shell/useSelectedSample'
import { TaxonomyChart } from './TaxonomyChart'
import { TaxonomyControls } from './TaxonomyControls'
import { TaxonomyHelp } from './TaxonomyHelp'
import { OWN_WORDS, WORDS } from './words'

type View = TaxonomyResponse['view']
/** The file of a chart: its sample (null: All Samples) and the settings its answer applied. */
type ExportHref = (sample: string | null, settings: View['settings']) => string

export function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-tax-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      <Link to="/taxonomy" search={(prev) => ({ ...prev, sample: undefined })}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

/**
 * Export: the chart shown, as one HTML file that opens offline (plan 4c,
 * D6), named by the server. A plain link to the export route with the
 * settings the answer applied (C6), so the file is of the chart on screen.
 * Offered only when a chart is drawn (the route answers 404 otherwise).
 * While the chart is not current, or is being replaced by the chart of new
 * settings, the link would give another chart than the one shown: it is then
 * a disabled button that says why, as the other exports are.
 */
export function TaxonomyExport({ view, sample, stale, updating, hrefOf = taxonomyExportUrl }: {
  view: View
  sample: string | null
  stale: Stale
  updating: boolean
  /** taxonomyExportUrl; the catalogue's examples link to a blank page. */
  hrefOf?: ExportHref
}) {
  const reasonId = useId()
  if (view.state !== 'ok' || view.figure === null) return null
  if (stale !== null || updating) {
    const reason = stale !== null ? staleWords(stale.receivedAt) : OWN_WORDS.exportWhileUpdating
    return (
      <div className="nm-tax-export">
        <button type="button" className="nm-tax-export-off" aria-disabled="true" aria-describedby={reasonId} title={reason}>
          <IconDownload size={16} aria-hidden="true" />
          {WORDS.export}
        </button>
        <VisuallyHidden id={reasonId}>{reason}</VisuallyHidden>
      </div>
    )
  }
  return (
    <div className="nm-tax-export">
      <a href={hrefOf(sample, view.settings)} download>
        <IconDownload size={16} aria-hidden="true" />
        {WORDS.export}
      </a>
    </div>
  )
}

/**
 * The controls, the Export link and the chart of one answer, in the order of
 * the current interface. `sample` and `stale` are the Export link's (absent:
 * no link, as in the catalogue's examples).
 */
export function TaxonomyLoaded({ view, updating, onChange, advancedOpen, onAdvancedToggle, sample, stale = null, exportHref }: {
  view: View
  updating: boolean
  onChange: (patch: TaxonomySettingsText) => void
  advancedOpen: boolean
  onAdvancedToggle: () => void
  sample?: string | null
  stale?: Stale
  exportHref?: ExportHref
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
      {sample === undefined ? null : (
        <div data-tax-part="export"><TaxonomyExport view={view} sample={sample} stale={stale} updating={updating} hrefOf={exportHref} /></div>
      )}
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
 * sections without its visually hidden h1; `exportHref` as TaxonomyExport's
 * `hrefOf`.
 */
export function TaxonomyPageBody({ exportHref }: { exportHref?: ExportHref } = {}) {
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
          {(data, stale) => (
            <TaxonomyLoaded
              view={data.view}
              sample={sample}
              stale={stale}
              exportHref={exportHref}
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
