import { Button, NativeSelect } from '@mantine/core'
import { useId, useState } from 'react'

import type { PrepDatabaseView } from '../api/client'
import { NoticeBox, NoticeRegions } from './notices'
import { localStamp, type PreparationNotice } from './outcome'
import { NOMENCLATURE_OPTIONS, OWN_WORDS, TAXID_OPTIONS, WORDS } from './words'

/**
 * The override's two selects, opened on the profile the server holds (Dash
 * seeds them the same way, seed_override_controls); without a profile,
 * Dash's defaults. The choice is the page's until Apply Override sends it.
 */
function OverrideForm({ database, waiting, onApply, onClear }: {
  database: PrepDatabaseView
  waiting: boolean
  onApply: (taxidsAreNcbi: boolean, nomenclature: string) => void
  onClear: () => void
}) {
  const heading = useId()
  const [taxids, setTaxids] = useState(database.taxids_are_ncbi === true ? 'true' : 'false')
  const [names, setNames] = useState<string>(database.nomenclature ?? 'unknown')
  return (
    <div role="group" aria-labelledby={heading} className="nm-prep-override">
      <strong id={heading}>{WORDS.overrideTitle}</strong>
      <p className="nm-prep-help">{WORDS.overrideHelp}</p>
      <div className="nm-prep-override-row">
        <NativeSelect size="xs" label={WORDS.taxonomyIds} value={taxids} onChange={(e) => setTaxids(e.currentTarget.value)}
          data={TAXID_OPTIONS.map(([value, label]) => ({ value, label }))} />
        <NativeSelect size="xs" label={WORDS.organismNames} value={names} onChange={(e) => setNames(e.currentTarget.value)}
          data={NOMENCLATURE_OPTIONS.map(([value, label]) => ({ value, label }))} />
        <div className="nm-prep-override-buttons">
          <Button size="xs" variant="default" disabled={waiting} onClick={() => onApply(taxids === 'true', names)}>
            {WORDS.applyOverride}
          </Button>
          <Button size="xs" variant="default" disabled={waiting} title={WORDS.clearTitle} onClick={onClear}>
            {WORDS.clear}
          </Button>
        </div>
      </div>
    </div>
  )
}

/**
 * The database the stages work on: its folder name, the taxonomy profile
 * with what detected it (or that the operator overrode it), the mapping
 * count, the last scan, what the watchlist cannot be screened for in this
 * database (cautions: an absent organism gives no result, not a negative
 * one) and the profile override. Every line is the server's.
 */
export function DatabaseSection({ database, waiting, onApply, onClear, notice, onDismiss }: {
  database: PrepDatabaseView | null
  waiting: boolean
  onApply: (taxidsAreNcbi: boolean, nomenclature: string) => void
  onClear: () => void
  /** The answer of the override's Apply or Clear, drawn beside them. */
  notice: PreparationNotice | null
  onDismiss: () => void
}) {
  const heading = useId()
  return (
    <section aria-labelledby={heading} className="nm-prep-section">
      <h2 id={heading} className="nm-prep-heading">{WORDS.databaseTitle}</h2>
      {database !== null && (
        <>
          <dl className="nm-prep-facts">
            {database.name !== null && (
              <div><dt>{OWN_WORDS.databaseFolder}</dt><dd><code>{database.name}</code></dd></div>
            )}
          </dl>
          <p className="nm-prep-line">{database.type_text}</p>
          <p className="nm-prep-line">{database.mapping_count_text}</p>
          <p className="nm-prep-line nm-prep-muted">
            {database.last_scan_at === null ? WORDS.lastScanNever : WORDS.lastScan(localStamp(database.last_scan_at))}
          </p>
          {database.coverage_summary !== null && <p className="nm-prep-line">{database.coverage_summary}</p>}
          {database.coverage_warnings.map((line) => (
            <NoticeBox key={line} level="warning" text={line} closable={false} />
          ))}
          {/* A new profile from the server opens the selects on it again. */}
          <OverrideForm key={`${database.taxids_are_ncbi}-${database.nomenclature}-${database.overridden}`}
            database={database} waiting={waiting} onApply={onApply} onClear={onClear} />
        </>
      )}
      <NoticeRegions notice={notice} label={OWN_WORDS.databaseNotices} onDismiss={onDismiss} />
    </section>
  )
}
