import { Button, Modal } from '@mantine/core'
import { IconChecks, IconExternalLink } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import type { WatchlistDatabase, WatchlistEntryView } from '../api/client'
import type { WatchlistJob } from './jobs'
import { JobRegions } from './notices'
import { OWN_WORDS, WORDS } from './words'

/** The databases in Dash's order, with their labels. */
const DATABASES: readonly (readonly [WatchlistDatabase, string])[] = [['ncbi', WORDS.ncbi], ['gtdb', WORDS.gtdb]]

export interface VerifyIdsProps {
  /** The databases ticked; Verify and Look up send them as they are. */
  databases: WatchlistDatabase[]
  onDatabases: (databases: WatchlistDatabase[]) => void
  /** The page's verification job. */
  follow: WatchlistJob
  /** Verify Taxonomy IDs was pressed: every entry, on and off. */
  onVerifyAll: () => void
}

/**
 * The Databases choice (NCBI and GTDB, both ticked as in Dash) and Verify
 * Taxonomy IDs, with the verification's progress, Cancel and outcome. The
 * choice is sent as it is: with none ticked the server says why nothing was
 * started. One verification at a time: Verify waits while one is asked for
 * or runs.
 */
export function VerifyIds({ databases, onDatabases, follow, onVerifyAll }: VerifyIdsProps) {
  const busy = follow.pending !== null || follow.running
  const set = (database: WatchlistDatabase, on: boolean) =>
    onDatabases(DATABASES.map(([d]) => d).filter((d) => (d === database ? on : databases.includes(d))))
  return (
    <div className="nm-wl-verify">
      <div className="nm-wl-verify-row">
        <div role="group" aria-label={OWN_WORDS.databasesGroup} title={WORDS.databasesTitle} className="nm-wl-databases">
          <span className="nm-wl-muted">{WORDS.databases}</span>
          {DATABASES.map(([database, label]) => (
            <label key={database} className="nm-wl-check">
              <input type="checkbox" checked={databases.includes(database)}
                onChange={(e) => set(database, e.currentTarget.checked)} />
              {label}
            </label>
          ))}
        </div>
        <Button size="xs" title={WORDS.verifyAllTitle} disabled={busy} loading={follow.pending === 'start'}
          leftSection={<IconChecks size={14} aria-hidden="true" />} onClick={onVerifyAll}>
          {WORDS.verifyAll}
        </Button>
      </div>
      <JobRegions follow={follow} label={OWN_WORDS.verifyNotices} />
    </div>
  )
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return <div className="nm-wl-detail"><strong>{label}</strong>{children}</div>
}

/**
 * The validated badge's dialog (Dash's "Validation Details"): what a name
 * lookup recorded on the entry, in Dash's order and words. A field the
 * lookup did not record is left out, as Dash leaves it out; the lineage and
 * the date say when they are missing.
 */
export function VerificationDialog({ entry, onClose }: { entry: WatchlistEntryView; onClose: () => void }) {
  const v = entry.verification
  return (
    <Modal opened onClose={onClose} size="lg" centered withCloseButton={false}
      title={<span className="nm-wl-dialog-title">{WORDS.detailsTitle}</span>}>
      <h3 className="nm-wl-detail-name">{entry.name}</h3>
      {v !== null && (
        <div className="nm-wl-details">
          {v.scientific_name !== null && <Line label={WORDS.apiVerifiedName}><span>{v.scientific_name}</span></Line>}
          {v.common_name !== null && <Line label={WORDS.detailsCommonName}><span>{v.common_name}</span></Line>}
          {v.rank !== null && <Line label={WORDS.taxonomicRank}><span>{v.rank}</span></Line>}
          <Line label={WORDS.lineage}>
            {v.lineage.length > 0
              ? <span className="nm-wl-lineage">{v.lineage.map((taxon, i) => <span key={`${i}-${taxon}`} className="nm-wl-badge">{taxon}</span>)}</span>
              : <span className="nm-wl-muted">{WORDS.notAvailable}</span>}
          </Line>
          {v.gtdb_taxonomy !== null && <Line label={WORDS.gtdbTaxonomy}><code>{v.gtdb_taxonomy}</code></Line>}
          <Line label={WORDS.externalLinks}>
            <span className="nm-wl-actions">
              {v.ncbi_link !== null && (
                <a href={v.ncbi_link} target="_blank" rel="noopener noreferrer">
                  <IconExternalLink size={14} aria-hidden="true" />{WORDS.ncbiTaxonomy}
                </a>
              )}
              {v.gtdb_link !== null && (
                <a href={v.gtdb_link} target="_blank" rel="noopener noreferrer">
                  <IconExternalLink size={14} aria-hidden="true" />{WORDS.gtdb}
                </a>
              )}
            </span>
          </Line>
          <p className="nm-wl-help"><strong>{WORDS.validatedOn}</strong>{v.date ?? WORDS.unknown}</p>
        </div>
      )}
      <div className="nm-wl-dialog-actions">
        <Button variant="default" onClick={onClose}>{WORDS.close}</Button>
      </div>
    </Modal>
  )
}
