import { Button, Modal, VisuallyHidden } from '@mantine/core'
import { IconAlertTriangle, IconChevronDown, IconChevronRight, IconDownload, IconFiles, IconTrash } from '@tabler/icons-react'
import { useId, useState, type ReactNode } from 'react'

import { WATCHLIST_DOWNLOAD_URL, type WatchlistEntryView, type WatchlistListView } from '../api/client'
import { useWatchlistListEntries } from '../api/queries'
import { StaleMark } from '../components/StateFrame'
import { configLevelStyle } from '../theme/tone'
import { errorText } from './jobs'
import { OWN_WORDS, WORDS } from './words'

/** How many entries of an opened list are drawn until Show all. */
const LIST_ENTRIES_SHOWN = 25

export interface ListFilesProps {
  lists: WatchlistListView[]
  /** True while a write is answered: every control that changes something waits. */
  waiting: boolean
  /** One list's switch: the wanted state. */
  onSetList: (list: WatchlistListView, enabled: boolean) => void
  /** One entry's switch inside an opened list: the wanted state. */
  onSetEntry: (entry: WatchlistEntryView, enabled: boolean) => void
  /** Remove was pressed on a custom list (the page asks first); `trigger` takes the focus back. */
  onRemoveList: (list: WatchlistListView, trigger: HTMLElement) => void
  /** The import control and its notices, under the custom lists. */
  importControl: ReactNode
}

function Caution({ text }: { text: string }) {
  const style = configLevelStyle('warning')
  return (
    <div className="nm-wl-box" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-wl-icon" />
      <div className="nm-wl-box-body"><span>{text}</span></div>
    </div>
  )
}

/**
 * The entries of one opened list (GET /watchlist/lists/{id}/entries, read
 * only while the list is open and dropped from the page when it closes), in
 * the file's order: at most LIST_ENTRIES_SHOWN until Show all, so an opened
 * list of 129 entries keeps the page small. Each entry's switch sends the
 * wanted state; an entry of a list that is switched off is not on the
 * watchlist, so its switch is drawn as it is and cannot be used. Entries
 * held while a refetch failed carry the page's mark (not current).
 */
function ListEntries({ list, waiting, onSetEntry }: {
  list: WatchlistListView; waiting: boolean; onSetEntry: ListFilesProps['onSetEntry']
}) {
  const query = useWatchlistListEntries(list.list_id)
  const [all, setAll] = useState(false)
  const data = query.data
  let body: ReactNode = null
  if (data === undefined) {
    if (query.isError) body = <Caution text={errorText(query.error, OWN_WORDS.watchlistError)} />
  } else if (data.message !== null) {
    body = <Caution text={data.message} />
  } else if (data.entries.length === 0) {
    body = <p className="nm-wl-empty">{WORDS.noPathogens}</p>
  } else {
    const shown = all ? data.entries : data.entries.slice(0, LIST_ENTRIES_SHOWN)
    body = (
      <>
        <table className="nm-wl-table nm-wl-nested">
          <thead>
            <tr>
              <th scope="col"><VisuallyHidden>{WORDS.enabled}</VisuallyHidden></th>
              <th scope="col">{WORDS.nestedName}</th>
              <th scope="col">{WORDS.nestedThreat}</th>
              <th scope="col">{WORDS.threshold}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((entry) => (
              <tr key={entry.entry_id} data-off={entry.enabled ? undefined : ''}>
                <td>
                  <input
                    type="checkbox"
                    role="switch"
                    className="nm-wl-switch"
                    aria-label={OWN_WORDS.screen(entry.name)}
                    checked={entry.enabled}
                    disabled={waiting || !entry.on_watchlist}
                    onChange={(e) => onSetEntry(entry, e.currentTarget.checked)}
                  />
                </td>
                <td title={entry.taxid === null ? undefined : WORDS.id(entry.taxid)}>{entry.name}</td>
                <td><span className="nm-wl-badge" title={entry.threat_meaning}>{entry.threat_label}</span></td>
                <td>{entry.alert_threshold}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!all && data.entries.length > LIST_ENTRIES_SHOWN && (
          <div>
            <Button size="xs" variant="default" onClick={() => setAll(true)}>{WORDS.showAll(data.entries.length)}</Button>
          </div>
        )}
      </>
    )
  }
  // Entries held from an earlier answer whose refetch failed must not look
  // current: the page's mark, with the time they were received.
  const stale = query.isError && data !== undefined
  return (
    // Focusable: the region scrolls (max-height in watchlist.css), and the
    // entries of a switched-off list hold only disabled switches, so without
    // a tab stop of its own a keyboard could not scroll it (axe
    // scrollable-region-focusable).
    <div role="region" aria-label={OWN_WORDS.listEntries(list.name)} aria-busy={query.isFetching || undefined}
      tabIndex={0} className="nm-wl-file-entries">
      {stale && <div><StaleMark receivedAt={query.dataUpdatedAt} /></div>}
      {body}
    </div>
  )
}

function ListItem({ list, waiting, onSetList, onSetEntry, onRemoveList }: {
  list: WatchlistListView; waiting: boolean
} & Pick<ListFilesProps, 'onSetList' | 'onSetEntry' | 'onRemoveList'>) {
  const [open, setOpen] = useState(false)
  const id = useId()
  const Chevron = open ? IconChevronDown : IconChevronRight
  return (
    <li className="nm-wl-file" data-list-id={list.list_id} data-off={list.enabled ? undefined : ''}>
      <div className="nm-wl-file-row">
        <input
          type="checkbox"
          role="switch"
          className="nm-wl-switch"
          aria-label={OWN_WORDS.screenList(list.name)}
          checked={list.enabled}
          disabled={waiting}
          onChange={(e) => onSetList(list, e.currentTarget.checked)}
        />
        <button type="button" className="nm-wl-file-toggle" aria-expanded={open} aria-controls={open ? id : undefined}
          onClick={() => setOpen(!open)}>
          <Chevron size={14} aria-hidden="true" />
          <span className="nm-wl-name">{list.name}</span>
        </button>
        <span className="nm-wl-badge">{list.source_label}</span>
        <span className="nm-wl-badge">{list.enabled ? WORDS.listActive : WORDS.listOff}</span>
        <span className="nm-wl-muted nm-wl-file-count">{WORDS.pathogens(list.entry_count)}</span>
        {list.deletable && (
          <Button size="xs" variant="default" aria-label={OWN_WORDS.removeList(list.name)} title={WORDS.removeListTitle}
            disabled={waiting} onClick={(e) => onRemoveList(list, e.currentTarget)}>
            <IconTrash size={14} aria-hidden="true" />
          </Button>
        )}
      </div>
      {list.description !== '' && <p className="nm-wl-help nm-wl-file-desc">{list.description}</p>}
      {list.invalid_sentence !== null && <Caution text={list.invalid_sentence} />}
      {open && (
        <div id={id}>
          <ListEntries list={list} waiting={waiting} onSetEntry={onSetEntry} />
        </div>
      )}
    </li>
  )
}

/** Dash's help on writing a watchlist file, with its YAML example. */
function FormatHelp() {
  const example = [
    WORDS.yaml01, WORDS.yaml02, WORDS.yaml03, WORDS.yaml04, WORDS.yaml05, WORDS.yaml06, WORDS.yaml07, WORDS.yaml08,
    WORDS.yaml09, WORDS.yaml10, WORDS.yaml11, WORDS.yaml12, WORDS.yaml13, WORDS.yaml14, WORDS.yaml15,
  ].join('\n')
  const optional = [WORDS.opt_names_alt, WORDS.opt_common_name, WORDS.opt_category, WORDS.opt_action_required, WORDS.opt_notes]
  return (
    <details className="nm-wl-help-details">
      <summary className="nm-wl-help">{WORDS.helpSummary}</summary>
      <p className="nm-wl-help">{WORDS.helpUploaded}</p>
      <p className="nm-wl-help">
        {WORDS.helpSavedLead}<code>{WORDS.helpSavedDir}</code>{WORDS.helpSavedDefault}<code>{WORDS.helpSavedHome}</code>
        {WORDS.helpSavedTail}
      </p>
      <p className="nm-wl-help">
        {WORDS.helpDownloadLead}{WORDS.helpDownloadUse}<strong>{WORDS.downloadYaml}</strong>{WORDS.helpDownloadTail}
      </p>
      <p className="nm-wl-help"><strong>{WORDS.helpFormat}</strong></p>
      <pre className="nm-wl-example">{example}</pre>
      <p className="nm-wl-help">
        {WORDS.helpOptional}
        {optional.map((name, i) => (
          <span key={name}>{i > 0 && ', '}<code>{name}</code></span>
        ))}
        .
      </p>
    </details>
  )
}

/**
 * The Watchlist Files section (Dash's accordion, closed when the page
 * opens): the built-in lists in quick-start order and the custom lists, as
 * the server sends them, each with its switch, its state, source and count,
 * and Remove for an operator's import. A list opens to its entries. Under
 * the custom lists: Import YAML Watchlist, Download as YAML (a plain link to
 * the server's file) and the help on the file format.
 */
export function ListFiles({ lists, waiting, onSetList, onSetEntry, onRemoveList, importControl }: ListFilesProps) {
  const heading = useId()
  const body = useId()
  const [open, setOpen] = useState(false)
  const item = (list: WatchlistListView) => (
    <ListItem key={list.list_id} list={list} waiting={waiting} onSetList={onSetList} onSetEntry={onSetEntry}
      onRemoveList={onRemoveList} />
  )
  return (
    <section className="nm-wl-card" aria-labelledby={heading}>
      <h2 className="nm-wl-card-title">
        <button type="button" id={heading} className="nm-wl-section-toggle" aria-expanded={open}
          aria-controls={open ? body : undefined} onClick={() => setOpen(!open)}>
          <IconFiles size={16} aria-hidden="true" />
          {WORDS.filesTitle}
        </button>
      </h2>
      {open && (
        <div id={body} className="nm-wl-files">
          <div>
            <h3 className="nm-wl-subheading">{WORDS.builtIn}</h3>
            <ul className="nm-wl-file-list" aria-label={WORDS.builtIn}>{lists.filter((l) => l.kind === 'builtin').map(item)}</ul>
          </div>
          <div>
            <h3 className="nm-wl-subheading">{WORDS.custom}</h3>
            <ul className="nm-wl-file-list" aria-label={WORDS.custom}>{lists.filter((l) => l.kind === 'custom').map(item)}</ul>
            {importControl}
            <a className="nm-wl-download" href={WATCHLIST_DOWNLOAD_URL} download>
              <IconDownload size={14} aria-hidden="true" />
              {WORDS.downloadYaml}
            </a>
            <FormatHelp />
          </div>
        </div>
      )}
    </section>
  )
}

/**
 * The confirmation of a custom list's deletion. Dash deletes at once; this
 * page asks first, and Remove sends the deletion. Nothing is deleted before.
 */
export function RemoveListDialog({ list, waiting, onConfirm, onClose }: {
  list: WatchlistListView; waiting: boolean; onConfirm: () => void; onClose: () => void
}) {
  return (
    <Modal opened onClose={onClose} centered withCloseButton={false} closeOnClickOutside={!waiting} closeOnEscape={!waiting}
      title={(
        <span className="nm-wl-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {WORDS.removeListTitle}
        </span>
      )}>
      <p className="nm-wl-dialog-text">{OWN_WORDS.removeListLead}<strong>{list.name}</strong>{OWN_WORDS.removeListTail}</p>
      <div className="nm-wl-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.cancel}</Button>
        <Button disabled={waiting} loading={waiting} leftSection={<IconTrash size={16} aria-hidden="true" />} onClick={onConfirm}>
          {WORDS.remove}
        </Button>
      </div>
    </Modal>
  )
}
