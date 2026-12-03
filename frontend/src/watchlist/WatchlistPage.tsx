import './watchlist.css'

import { Button } from '@mantine/core'
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import {
  api, watchlistQuery, type WatchlistEntryView, type WatchlistResponse, type WatchlistSearchText,
} from '../api/client'
import { useWatchlist } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { configLevelStyle } from '../theme/tone'
import { EditDialog } from './EditDialog'
import { EntryTable } from './EntryTable'
import { NoticeRegions } from './notices'
import { QuickStart } from './QuickStart'
import { RemoveDialog } from './RemoveDialog'
import { OWN_WORDS, WORDS } from './words'
import { useWatchlistWrite } from './write'

/** A parameter's first value when it is a non-empty text (as the router's validateWatchlistSearch). */
function firstText(raw: unknown): string | undefined {
  const value = Array.isArray(raw) ? raw[0] : raw
  return typeof value === 'string' && value !== '' ? value : undefined
}

/** The page's search and page as the URL holds them, and the function that writes them. */
function useWatchlistSearch(): [WatchlistSearchText, (patch: WatchlistSearchText) => void] {
  const raw = useSearch({ strict: false }) as Record<string, unknown>
  const navigate = useNavigate()
  const search = { q: firstText(raw.q), page: firstText(raw.page) }
  const write = (patch: WatchlistSearchText) => {
    void navigate({ to: '.', search: (prev: Record<string, unknown>) => ({ ...prev, ...patch }) } as never)
  }
  return [search, write]
}

/** A sentence of the server's in a box of its level. */
function Note({ level, text, label }: { level: string; text: string; label?: string }) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-wl-box" role={label === undefined ? undefined : 'region'} aria-label={label}
      style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-wl-icon" />
      <div className="nm-wl-box-body"><span>{text}</span></div>
    </div>
  )
}

/** The counts of the stats bar, in Dash's order and words; every number is the server's. */
function Stats({ view }: { view: WatchlistResponse }) {
  const { stats } = view
  return (
    <div role="group" aria-label={OWN_WORDS.stats} className="nm-wl-stats">
      <span><strong>{stats.total}</strong>{WORDS.total}</span>
      <span><strong>{stats.active}</strong>{WORDS.active}</span>
      <span className="nm-wl-muted" title={WORDS.nameCheckedTitle}><strong>{stats.validated}</strong>{WORDS.nameChecked}</span>
      <span className="nm-wl-badge" title={WORDS.criticalTitle}>{WORDS.critical(stats.critical)}</span>
      <span className="nm-wl-badge" title={WORDS.highTitle}>{WORDS.high(stats.high)}</span>
      <span className="nm-wl-badge" title={WORDS.moderateTitle}>{WORDS.moderate(stats.moderate)}</span>
      <span className="nm-wl-badge" title={WORDS.lowTitle}>{WORDS.low(stats.low)}</span>
    </div>
  )
}

/**
 * The Watchlist page of one answer: the startup note, the shared-instances
 * note, the stats, the quick-start lists, the validation note and the
 * Monitored Pathogens table, in Dash's order, with the edit and Remove
 * dialogs. The page decides only which dialog is open and which write is in
 * flight; every count, word and outcome is the server's.
 */
export function WatchlistBody({ view, stale }: { view: WatchlistResponse; stale: Stale }) {
  const [search, setSearch] = useWatchlistSearch()
  const write = useWatchlistWrite()
  const [editing, setEditing] = useState<WatchlistEntryView | null>(null)
  const [removing, setRemoving] = useState<WatchlistEntryView | null>(null)
  const waiting = write.pending !== null
  const startup = configLevelStyle('warning')

  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      {view.startup_note !== null && (
        <div className="nm-wl-box" role="region" aria-label={OWN_WORDS.startupNote}
          style={{ background: startup.bg, borderColor: startup.border, color: startup.fg }}>
          <IconAlertTriangle size={16} aria-hidden="true" className="nm-wl-icon" />
          <div className="nm-wl-box-body">
            <span><strong>{WORDS.startupLead}</strong>{view.startup_note}</span>
            <div>
              <Button size="xs" variant="default" disabled={waiting}
                onClick={() => void write.send('dismiss', api.watchlistStartupNoteDismiss)}>
                {WORDS.dismiss}
              </Button>
            </div>
          </div>
        </div>
      )}
      {view.shared_note !== null && <Note level="info" text={view.shared_note} />}
      <Stats view={view} />
      <p className="nm-wl-help">
        <IconInfoCircle size={14} aria-hidden="true" className="nm-wl-icon" /> {WORDS.intro}
      </p>
      <NoticeRegions notice={write.notice} label={OWN_WORDS.notices} onDismiss={write.dismiss} />
      <QuickStart
        lists={view.lists}
        waiting={waiting}
        onSet={(list, enabled) => void write.send(`list:${list.list_id}`, () => api.watchlistList(list.list_id, enabled))}
      />
      <p className="nm-wl-help">{view.validation_note}</p>
      <EntryTable
        view={view}
        search={search.q ?? ''}
        waiting={waiting}
        onSearch={(q) => setSearch({ q: q.trim() === '' ? undefined : q, page: undefined })}
        onPage={(n) => setSearch({ page: n <= 1 ? undefined : String(n) })}
        onAll={(enabled) => void write.send('all', () => api.watchlistAllEnabled(enabled))}
        onSet={(entry, enabled) => void write.send(`entry:${entry.entry_id}`,
          () => api.watchlistEntriesEnabled([entry.entry_id], enabled))}
        onEdit={setEditing}
        onRemove={setRemoving}
      />
      {editing !== null && (
        <EditDialog
          key={editing.entry_id}
          entry={editing}
          onClose={() => setEditing(null)}
          onSaved={(sentence) => {
            setEditing(null)
            write.announce({ kind: 'changed', sentence })
          }}
        />
      )}
      {removing !== null && (
        <RemoveDialog
          entry={removing}
          waiting={waiting}
          onClose={() => setRemoving(null)}
          onConfirm={() => {
            const entry = removing
            void write.send(`remove:${entry.entry_id}`, () => api.watchlistCustomRemove(entry.entry_id))
              .then(() => setRemoving(null))
          }}
        />
      )}
    </>
  )
}

/**
 * The Watchlist page, from GET /watchlist: its search and page are the URL's
 * `q` and `page`, sent as they are; the server normalises them and answers
 * with one page of entries. `config.changed` (published when the watchlist's
 * version moves) refetches it, as does every change made here.
 */
export function WatchlistPage() {
  const [search] = useWatchlistSearch()
  const query = useWatchlist(watchlistQuery(search))
  return (
    <div className="nm-wl">
      <h1 className="nm-wl-title">{WORDS.page}</h1>
      {/* The body places its own "Not current" mark: a frame that wrapped it
          while stale would mount it anew and lose an open dialog and a write
          in flight. */}
      <QueryFrame query={query} errorText={OWN_WORDS.watchlistError} marksStale>
        {(d, stale) => (d.state === 'error'
          ? <StateFrame state="error" errorText={d.message ?? OWN_WORDS.watchlistError}>{null}</StateFrame>
          : <WatchlistBody view={d} stale={stale} />)}
      </QueryFrame>
    </div>
  )
}
