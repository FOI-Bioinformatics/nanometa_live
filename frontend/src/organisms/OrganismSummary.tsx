import { useId } from 'react'

import type { components } from '../api/schema'
import { Count } from '../components/Count'
import { StaleMark, type Stale } from '../components/StateFrame'
import { ViewStateNotice } from './ViewStateNotice'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Row = components['schemas']['OrganismRowView']

/**
 * The summary of the sample shown: organisms found, sequences analysed, the
 * share identified (the API's text) and the most abundant organism among the
 * rows the filters select (`mostAbundant`, chosen by the page; null reads
 * "N/A"), then every note as sent (unless the page shows them itself). A view with no rows says why in the API's
 * words and shows no figures, so it is never read as counts of zero.
 */
export function OrganismSummary({ view, mostAbundant, stale = null, withNotes = true }:
  { view: View; mostAbundant: Row | null; stale?: Stale; withNotes?: boolean }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="nm-org-summary">
      <h2 id={id} className="nm-org-heading">{WORDS.summaryHeading}</h2>
      {stale !== null ? <div><StaleMark receivedAt={stale.receivedAt} /></div> : null}
      {view.state !== 'ok' ? <ViewStateNotice view={view} /> : (
        <>
          <dl className="nm-org-tiles">
            <Tile label={WORDS.organismsFound}><Count value={view.organisms_found} /></Tile>
            <Tile label={WORDS.sequencesAnalyzed}>
              {view.total_reads === null ? WORDS.notAvailable : <Count value={view.total_reads} />}
            </Tile>
            <Tile label={WORDS.sequencesIdentified} title={WORDS.sequencesIdentifiedTooltip}>
              {view.classification_rate_text}
            </Tile>
            <Tile label={WORDS.mostAbundant}>
              {mostAbundant === null ? WORDS.notAvailable : (
                <>
                  <span>{mostAbundant.name}</span>{' '}
                  <small>({mostAbundant.abundance_text})</small>
                </>
              )}
            </Tile>
          </dl>
        </>
      )}
      {withNotes ? <OrganismNotes notes={view.notes} /> : null}
    </section>
  )
}

/**
 * Every note of the view as sent, in a list; nothing without notes. The page
 * puts it above everything else and asks the summary to leave it out.
 */
export function OrganismNotes({ notes }: { notes: readonly string[] }) {
  if (notes.length === 0) return null
  return <ul className="nm-org-notes">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
}

function Tile({ label, title, children }: { label: string; title?: string; children: React.ReactNode }) {
  return (
    <div className="nm-org-tile">
      <dt title={title}>{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}
