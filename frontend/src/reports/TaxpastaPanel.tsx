import { IconTable } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { formatCount } from '../components/format'
import { WORDS } from './words'

type Taxpasta = components['schemas']['TaxpastaViewModel']

/**
 * The standardized abundance table: the taxa the API sends (the top 25 by
 * total count, named as the Kraken2 report names them) as rows, the samples
 * as columns, in the order sent. The Taxon column stays in view when a
 * table of many samples scrolls sideways.
 */
export function TaxpastaPanel({ taxpasta: t }: { taxpasta: Taxpasta }) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className="nm-rep-card">
      <h2 id={headingId} className="nm-rep-heading">
        <IconTable size={18} aria-hidden="true" />
        <span>{WORDS.taxpasta}<span className="nm-rep-qualifier">{WORDS.taxpastaSummary(t.summary)}</span></span>
      </h2>
      <div className="nm-rep-body nm-rep-scroll" tabIndex={0} role="group" aria-labelledby={headingId}>
        <table className="nm-rep-table" aria-labelledby={headingId}>
          <thead>
            <tr>
              <th scope="col" className="nm-rep-sticky">{WORDS.columnTaxon}</th>
              <th scope="col" data-numeric="">{WORDS.columnTotal}</th>
              {t.samples.map((s) => <th key={s} scope="col" data-numeric="">{s}</th>)}
            </tr>
          </thead>
          <tbody>
            {t.taxa.map((row) => (
              <tr key={row.taxid}>
                <th scope="row" className="nm-rep-sticky">{row.name}</th>
                <td data-numeric="">{formatCount(row.total)}</td>
                {row.counts.map((c, i) => <td key={t.samples[i]} data-numeric="">{formatCount(c)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
