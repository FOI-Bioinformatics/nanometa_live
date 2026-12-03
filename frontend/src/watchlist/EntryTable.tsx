import { Button, VisuallyHidden } from '@mantine/core'
import {
  IconCircleCheck, IconPencil, IconSearch, IconShieldExclamation, IconToggleLeft, IconToggleRight, IconTrash,
} from '@tabler/icons-react'
import { useId, useState, type FormEvent, type ReactNode, type Ref } from 'react'

import type { WatchlistEntryView, WatchlistResponse } from '../api/client'
import { PAGER_WORDS } from '../components/pagerWords'
import { configLevelStyle } from '../theme/tone'
import { ORGANISM_TYPE_OPTIONS, OWN_WORDS, WORDS } from './words'

export interface EntryTableProps {
  view: WatchlistResponse
  /** The search as the URL holds it (what was submitted last). */
  search: string
  /** True while a write is answered: every control that changes something waits. */
  waiting: boolean
  /** True while another page or search is asked for and this one is still shown. */
  updating?: boolean
  onSearch: (q: string) => void
  onPage: (page: number) => void
  /** Enable All: every entry, switched on. */
  onEnableAll: () => void
  /** Disable All was pressed (the page asks first); `trigger` takes the focus back. */
  onDisableAll: (trigger: HTMLElement) => void
  /** One entry's switch: the wanted state. */
  onSet: (entry: WatchlistEntryView, enabled: boolean) => void
  /** The control that opened a dialog is `trigger`; it takes the focus back when the dialog closes. */
  onEdit: (entry: WatchlistEntryView, trigger: HTMLElement) => void
  onRemove: (entry: WatchlistEntryView, trigger: HTMLElement) => void
  /** A row's Verify: this entry, against the chosen databases. */
  onVerify: (entry: WatchlistEntryView) => void
  /** True while a verification is asked for or runs: every Verify waits. */
  verifying: boolean
  /** The validated badge was pressed: its dialog; `trigger` takes the focus back. */
  onDetails: (entry: WatchlistEntryView, trigger: HTMLElement) => void
  /** The table's heading, which takes the focus when the control that opened a dialog is gone. */
  headingRef?: Ref<HTMLHeadingElement>
}

const TYPE_LABELS: ReadonlyMap<string, string> = new Map(ORGANISM_TYPE_OPTIONS)

/** A caution sentence of the server's, above the table. */
function Caution({ text, children }: { text: string; children?: ReactNode }) {
  const style = configLevelStyle('warning')
  return (
    <div className="nm-wl-box" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-wl-icon" />
      <div className="nm-wl-box-body"><span>{text}</span>{children}</div>
    </div>
  )
}

type RowActions = Pick<EntryTableProps, 'onSet' | 'onEdit' | 'onRemove' | 'onVerify' | 'verifying' | 'onDetails'>

function Row({ entry, waiting, onSet, onEdit, onRemove, onVerify, verifying, onDetails }: {
  entry: WatchlistEntryView; waiting: boolean
} & RowActions) {
  const type = entry.organism_type === null ? null : TYPE_LABELS.get(entry.organism_type) ?? entry.organism_type
  return (
    <tr data-entry-id={entry.entry_id} data-off={entry.enabled ? undefined : ''}>
      <td>
        <span className="nm-wl-name">{entry.name}</span>
        {entry.common_name !== '' && <span className="nm-wl-muted"> ({entry.common_name})</span>}
        {type !== null && <span className="nm-wl-badge">{type}</span>}
        {entry.annotation !== '' && <span className="nm-wl-annotation">{entry.annotation}</span>}
        {entry.taxid !== null && <span className="nm-wl-muted nm-wl-line" title={WORDS.idTitle}>{WORDS.id(entry.taxid)}</span>}
      </td>
      <td><span className="nm-wl-badge" title={entry.threat_meaning}>{entry.threat_label}</span></td>
      <td><span className="nm-wl-badge">{entry.bsl_label}</span></td>
      <td>
        <span className="nm-wl-badge" title={WORDS.mappingTitle} data-mapping={entry.mapping_state}>{entry.mapping_label}</span>
        {entry.mapping_db_name !== null && entry.mapping_db_name !== '' && (
          <span className="nm-wl-muted nm-wl-line">{entry.mapping_db_name}</span>
        )}
        {entry.mapping_db_taxid !== null && <span className="nm-wl-muted nm-wl-line">{WORDS.dbTaxid(entry.mapping_db_taxid)}</span>}
      </td>
      <td>
        {entry.verification === null ? (
          <span className="nm-wl-muted">{entry.validation_label}</span>
        ) : (
          <button type="button" className="nm-wl-link" title={WORDS.detailsTitle} onClick={(e) => onDetails(entry, e.currentTarget)}>
            <IconCircleCheck size={14} aria-hidden="true" className="nm-wl-icon" /> {entry.validation_label}
            <VisuallyHidden>{OWN_WORDS.detailsOf(entry.name)}</VisuallyHidden>
          </button>
        )}
      </td>
      <td>
        {entry.genome_label !== null && <span className="nm-wl-line">{entry.genome_label}</span>}
        {entry.blast_label !== null && <span className="nm-wl-muted nm-wl-line">{entry.blast_label}</span>}
      </td>
      <td>
        <div className="nm-wl-actions">
          <Button size="xs" variant="default" aria-label={WORDS.editTitle(entry.name)} title={WORDS.editTitle(entry.name)}
            leftSection={<IconPencil size={14} aria-hidden="true" />} onClick={(e) => onEdit(entry, e.currentTarget)}>
            {WORDS.edit}
          </Button>
          <Button size="xs" variant="default" aria-label={OWN_WORDS.verifyEntry(entry.name)} title={WORDS.verifyTitle(entry.name)}
            leftSection={<IconCircleCheck size={14} aria-hidden="true" />} disabled={verifying} onClick={() => onVerify(entry)}>
            {WORDS.verify}
          </Button>
          <input
            type="checkbox"
            role="switch"
            className="nm-wl-switch"
            aria-label={OWN_WORDS.screen(entry.name)}
            checked={entry.enabled}
            disabled={waiting}
            onChange={(e) => onSet(entry, e.currentTarget.checked)}
          />
          {entry.removable && (
            <Button size="xs" variant="default" aria-label={WORDS.removeTitle(entry.name)} title={WORDS.removeTitle(entry.name)}
              disabled={waiting} onClick={(e) => onRemove(entry, e.currentTarget)}>
              <IconTrash size={14} aria-hidden="true" />
            </Button>
          )}
        </div>
      </td>
    </tr>
  )
}

/**
 * The Monitored Pathogens table: the search (sent when submitted, as Dash's
 * debounced input sends on Enter or when it loses the focus), Enable All and
 * Disable All, one server page of entries (only the rows of that page are
 * drawn) and the page controls. Every word about an entry is the server's.
 */
export function EntryTable({
  view, search, waiting, updating = false, onSearch, onPage, onEnableAll, onDisableAll, onSet, onEdit, onRemove, onVerify,
  verifying, onDetails, headingRef,
}: EntryTableProps) {
  const heading = useId()
  const [text, setText] = useState(search)
  // The URL's search is the one submitted; a change elsewhere (Back) shows it.
  const [seen, setSeen] = useState(search)
  if (seen !== search) {
    setSeen(search)
    setText(search)
  }
  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (text.trim() !== search.trim()) onSearch(text)
  }
  return (
    <section className="nm-wl-card" aria-labelledby={heading} aria-busy={updating || undefined}>
      <div className="nm-wl-table-head">
        <div className="nm-wl-card-title">
          <IconShieldExclamation size={16} aria-hidden="true" />
          <h2 id={heading} ref={headingRef} tabIndex={-1} className="nm-wl-heading">{WORDS.tableTitle}</h2>
          <span className="nm-wl-count">{view.total_matches}</span>
        </div>
        <form role="search" className="nm-wl-search" onSubmit={submit}>
          <IconSearch size={14} aria-hidden="true" />
          <input
            type="search"
            aria-label={OWN_WORDS.search}
            placeholder={WORDS.searchPlaceholder}
            value={text}
            onChange={(e) => setText(e.currentTarget.value)}
            onBlur={() => submit()}
          />
        </form>
        <div className="nm-wl-bulk">
          <span className="nm-wl-muted">{WORDS.bulk}</span>
          <Button size="xs" variant="default" title={OWN_WORDS.enableAllTitle} disabled={waiting}
            leftSection={<IconToggleRight size={14} aria-hidden="true" />} onClick={onEnableAll}>
            {WORDS.enableAll}
          </Button>
          <Button size="xs" variant="default" title={OWN_WORDS.disableAllTitle} disabled={waiting}
            leftSection={<IconToggleLeft size={14} aria-hidden="true" />} onClick={(e) => onDisableAll(e.currentTarget)}>
            {WORDS.disableAll}
          </Button>
        </div>
      </div>
      {view.index_missing_sentence !== null && <Caution text={view.index_missing_sentence} />}
      {view.invalid_files_sentence !== null && (
        <Caution text={view.invalid_files_sentence}>
          <ul className="nm-wl-list">
            {view.invalid_files.map((f) => <li key={f.file_name}><code>{f.file_name}</code>: {f.problem}</li>)}
          </ul>
        </Caution>
      )}
      {view.genome_note !== null && <p className="nm-wl-help">{view.genome_note}</p>}
      {view.entries.length === 0 ? (
        <p className="nm-wl-empty">{view.empty_sentence ?? ''}</p>
      ) : (
        <div className="nm-wl-table-wrap">
          <table className="nm-wl-table" aria-labelledby={heading}>
            <thead>
              <tr>
                <th scope="col">{WORDS.organism}</th>
                <th scope="col" title={WORDS.riskTitle}>{WORDS.risk}</th>
                <th scope="col" title={WORDS.safetyTitle}>{WORDS.safety}</th>
                <th scope="col">{WORDS.inDatabase}</th>
                <th scope="col" title={WORDS.nameCheckTitle}>{WORDS.nameCheck}</th>
                <th scope="col">{WORDS.genome}</th>
                <th scope="col">{WORDS.actions}</th>
              </tr>
            </thead>
            <tbody>
              {view.entries.map((entry) => (
                <Row key={entry.entry_id} entry={entry} waiting={waiting} onSet={onSet} onEdit={onEdit} onRemove={onRemove}
                  onVerify={onVerify} verifying={verifying} onDetails={onDetails} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {view.pages > 1 && (
        <div className="nm-wl-pager">
          <button type="button" disabled={view.page <= 1} onClick={() => onPage(view.page - 1)}>{PAGER_WORDS.previousPage}</button>
          <span>{PAGER_WORDS.pageOf(view.page, view.pages)}</span>
          <button type="button" disabled={view.page >= view.pages} onClick={() => onPage(view.page + 1)}>{PAGER_WORDS.nextPage}</button>
        </div>
      )}
    </section>
  )
}
