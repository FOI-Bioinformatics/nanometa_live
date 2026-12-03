import './watchlist.css'

import { Button } from '@mantine/core'
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react'
import { useNavigate, useSearch } from '@tanstack/react-router'
import { useEffect, useRef, useState } from 'react'

import {
  api, watchlistQuery, type WatchlistDatabase, type WatchlistEntryView, type WatchlistListView, type WatchlistResponse, type WatchlistSearchText,
} from '../api/client'
import { useWatchlist } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { configLevelStyle } from '../theme/tone'
import { AddSpecies } from './AddSpecies'
import { DisableAllDialog } from './DisableAllDialog'
import { EditDialog } from './EditDialog'
import { EntryTable } from './EntryTable'
import { ImportList } from './ImportList'
import { useWatchlistJob, type WatchlistJob } from './jobs'
import { ListFiles, RemoveListDialog } from './ListFiles'
import { NoticeRegions } from './notices'
import { QuickStart } from './QuickStart'
import { RemoveDialog } from './RemoveDialog'
import { VerificationDialog, VerifyIds } from './VerifyIds'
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

type Write = ReturnType<typeof useWatchlistWrite>

/**
 * The page's jobs (an import, a verification, a lookup) and the Databases
 * choice that Verify and Look up send (both ticked, as in Dash). They belong
 * to the page above the body, so a job's progress and outcome outlive a
 * change of the body.
 */
export interface WatchlistTasks {
  importJob: WatchlistJob
  verifyJob: WatchlistJob
  lookupJob: WatchlistJob
  databases: WatchlistDatabase[]
  setDatabases: (databases: WatchlistDatabase[]) => void
}

function useWatchlistTasks(): WatchlistTasks {
  const importJob = useWatchlistJob()
  const verifyJob = useWatchlistJob()
  // A lookup changes nothing on the watchlist: its end reads nothing again.
  const lookupJob = useWatchlistJob(false)
  const [databases, setDatabases] = useState<WatchlistDatabase[]>(['ncbi', 'gtdb'])
  return { importJob, verifyJob, lookupJob, databases, setDatabases }
}

/** Which dialog is open: the edit dialog or the Remove confirmation of one entry, or Disable All's confirmation. */
type Dialog =
  | { kind: 'edit'; entry: WatchlistEntryView }
  | { kind: 'remove'; entry: WatchlistEntryView }
  | { kind: 'disable-all' }
  | { kind: 'remove-list'; list: WatchlistListView }
  | { kind: 'details'; entry: WatchlistEntryView }

/**
 * The Watchlist page of one answer: the startup note, the shared-instances
 * note, the stats, the quick-start lists, the validation note and the
 * Monitored Pathogens table, in Dash's order, with the edit, Remove and
 * Disable All dialogs. The page decides only which dialog is open; every
 * count, word and outcome is the server's. The writes (`write`) belong to
 * the page above this body, so an answer that arrives while another page of
 * the table is asked for is still stated.
 */
export function WatchlistBody({ view, stale, write, tasks, updating = false }: {
  view: WatchlistResponse; stale: Stale; write: Write; tasks: WatchlistTasks; updating?: boolean
}) {
  const [search, setSearch] = useWatchlistSearch()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const waiting = write.pending !== null
  const { verifyJob } = tasks
  const verifying = verifyJob.pending !== null || verifyJob.running
  // A verification of every entry, or of the entries named; the job it
  // starts replaces the outcome of the one before.
  const verify = (entryIds?: string[]) => {
    verifyJob.clear()
    void verifyJob.start(() => api.watchlistVerify(tasks.databases, entryIds))
  }
  const verifyAll = () => verify()
  const startup = configLevelStyle('warning')

  // A Mantine Modal mounted open and unmounted on close returns no focus, so
  // the control that opened a dialog takes it back here; when that control is
  // gone (a removed row) the table's heading takes it.
  const returnTo = useRef<HTMLElement | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const open = (next: Dialog, trigger: HTMLElement) => {
    returnTo.current = trigger
    setDialog(next)
  }
  useEffect(() => {
    if (dialog !== null || returnTo.current === null) return
    const target = returnTo.current
    returnTo.current = null
    if (target.isConnected && !(target as HTMLButtonElement).disabled) target.focus()
    else heading.current?.focus()
  }, [dialog])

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
      <VerifyIds
        databases={tasks.databases}
        onDatabases={tasks.setDatabases}
        follow={tasks.verifyJob}
        onVerifyAll={verifyAll}
      />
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
        updating={updating}
        headingRef={heading}
        onSearch={(q) => setSearch({ q: q.trim() === '' ? undefined : q, page: undefined })}
        onPage={(n) => setSearch({ page: n <= 1 ? undefined : String(n) })}
        onEnableAll={() => void write.send('all', () => api.watchlistAllEnabled(true))}
        onDisableAll={(trigger) => open({ kind: 'disable-all' }, trigger)}
        onSet={(entry, enabled) => void write.send(`entry:${entry.entry_id}`,
          () => api.watchlistEntriesEnabled([entry.entry_id], enabled))}
        onEdit={(entry, trigger) => open({ kind: 'edit', entry }, trigger)}
        onRemove={(entry, trigger) => open({ kind: 'remove', entry }, trigger)}
        onVerify={(entry) => verify([entry.entry_id])}
        verifying={verifying}
        onDetails={(entry, trigger) => open({ kind: 'details', entry }, trigger)}
      />
      <ListFiles
        lists={view.lists}
        waiting={waiting}
        onSetList={(list, enabled) => void write.send(`list:${list.list_id}`, () => api.watchlistList(list.list_id, enabled))}
        onSetEntry={(entry, enabled) => void write.send(`entry:${entry.entry_id}`,
          () => api.watchlistEntriesEnabled([entry.entry_id], enabled))}
        onRemoveList={(list, trigger) => open({ kind: 'remove-list', list }, trigger)}
        importControl={<ImportList follow={tasks.importJob} />}
      />
      <AddSpecies follow={tasks.lookupJob} databases={tasks.databases} waiting={waiting} />
      {dialog?.kind === 'edit' && (
        <EditDialog
          key={dialog.entry.entry_id}
          entry={dialog.entry}
          onClose={() => setDialog(null)}
          onSaved={(sentence) => {
            setDialog(null)
            write.announce({ kind: 'changed', sentence })
          }}
        />
      )}
      {dialog?.kind === 'remove' && (
        <RemoveDialog
          entry={dialog.entry}
          waiting={waiting}
          onClose={() => setDialog(null)}
          onConfirm={() => {
            const { entry } = dialog
            void write.send(`remove:${entry.entry_id}`, () => api.watchlistCustomRemove(entry.entry_id))
              .then(() => setDialog(null))
          }}
        />
      )}
      {dialog?.kind === 'details' && <VerificationDialog entry={dialog.entry} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'remove-list' && (
        <RemoveListDialog
          list={dialog.list}
          waiting={waiting}
          onClose={() => setDialog(null)}
          onConfirm={() => {
            const { list } = dialog
            void write.send(`remove-list:${list.list_id}`, () => api.watchlistListDelete(list.list_id))
              .then(() => setDialog(null))
          }}
        />
      )}
      {dialog?.kind === 'disable-all' && (
        <DisableAllDialog
          sentence={view.disable_all_sentence}
          waiting={waiting}
          onClose={() => setDialog(null)}
          onConfirm={() => {
            void write.send('all', () => api.watchlistAllEnabled(false)).then(() => setDialog(null))
          }}
        />
      )}
    </>
  )
}

/**
 * The Watchlist page, from GET /watchlist: its search and page are the URL's
 * `q` and `page`, sent as they are; the server normalises them and answers
 * with one page of entries. While another page or search is asked for, the
 * page shown stays drawn. `config.changed` (published when the watchlist's
 * version moves) refetches it, as does every change made here.
 */
export function WatchlistPage() {
  const [search] = useWatchlistSearch()
  const query = useWatchlist(watchlistQuery(search))
  const write = useWatchlistWrite()
  const tasks = useWatchlistTasks()
  return (
    <div className="nm-wl">
      <h1 className="nm-wl-title">{WORDS.page}</h1>
      {/* The body places its own "Not current" mark: a frame that wrapped it
          while stale would mount it anew and lose an open dialog. */}
      <QueryFrame query={query} errorText={OWN_WORDS.watchlistError} marksStale>
        {(d, stale) => (d.state === 'error'
          ? (
            <>
              <StateFrame state="error" errorText={d.message ?? OWN_WORDS.watchlistError}>{null}</StateFrame>
              <NoticeRegions notice={write.notice} label={OWN_WORDS.notices} onDismiss={write.dismiss} />
            </>
          )
          : <WatchlistBody view={d} stale={stale} write={write} tasks={tasks} updating={query.isPlaceholderData} />)}
      </QueryFrame>
    </div>
  )
}
