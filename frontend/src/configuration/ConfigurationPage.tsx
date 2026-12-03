import './configuration.css'

import { ActionIcon, Button } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { IconCheck, IconX } from '@tabler/icons-react'
import { useCallback, useMemo, useState, type ReactNode } from 'react'

import {
  api, ApiError, type ConfigFieldView, type ConfigNoticeView, type ConfigRefusalView,
  type ConfigurationResponse, type ConfigurationViewModel, type ConfigValue,
} from '../api/client'
import { keys, useConfiguration } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import { useDraft } from './draft'
import { Field } from './Field'
import { FieldGroup } from './FieldGroup'
import { FolderDialog } from './FolderDialog'
import {
  draftValue, editDraft, fieldsByKey, fieldState, formMode, isShown, numberRefusals, requestValues,
} from './form'
import { OWN_WORDS, WORDS } from './words'

/**
 * The answer of the last request this page sent: an accepted change's notice
 * (polite), and a refusal, the numbers refused before anything was sent, a
 * stale answer, a 403 or a request without an answer (assertive). Every
 * sentence is the server's, except the page's own words for a request that
 * got no answer and the fixed heading of the numbers refused.
 */
type PageNotice =
  | { kind: 'notice'; notice: ConfigNoticeView }
  | { kind: 'refusal'; refusal: Pick<ConfigRefusalView, 'title' | 'message' | 'level'>; lines?: string[] }
  | { kind: 'stale'; message: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

function NoticeBox({ level, title, text, lines, onDismiss, children }: {
  level: string; title?: string; text: string | null; lines?: string[]; onDismiss: () => void; children?: ReactNode
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-config-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-config-sentence-icon" />
      <div className="nm-config-notice-body">
        {title !== undefined && <strong>{title}</strong>}
        {text !== null && <span className="nm-config-message">{text}</span>}
        {lines !== undefined && lines.length > 0 && <ul className="nm-config-notice-lines">{lines.map((l) => <li key={l}>{l}</li>)}</ul>}
        {children}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={OWN_WORDS.dismiss} onClick={onDismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

function noticeBox(notice: PageNotice, dismiss: () => void): ReactNode {
  switch (notice.kind) {
    case 'notice':
      return <NoticeBox level={notice.notice.level} title={notice.notice.title} text={notice.notice.message} onDismiss={dismiss} />
    case 'refusal':
      return (
        <NoticeBox level={notice.refusal.level} title={notice.refusal.title} text={notice.refusal.message}
          lines={notice.lines} onDismiss={dismiss} />
      )
    case 'stale':
      return <NoticeBox level="warning" text={notice.message} onDismiss={dismiss} />
    case 'denied':
      return (
        <NoticeBox level="danger" text={notice.sentence ?? RUN_WORDS.deniedFallback} onDismiss={dismiss}>
          {notice.reload && <Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button>}
        </NoticeBox>
      )
    case 'failed':
      return <NoticeBox level="danger" text={OWN_WORDS.requestFailed} onDismiss={dismiss} />
  }
}

/** The titles of the groups holding any of `keys`. */
function groupsHolding(view: ConfigurationViewModel, fieldKeys: string[]): string[] {
  return view.groups.filter((g) => g.fields.some((f) => fieldKeys.includes(f.key))).map((g) => g.title)
}

/**
 * The form of one configuration version. The draft (unsaved edits) is the
 * only state the page decides; whether a field is shown, enabled or held,
 * its words, bounds and options, and every outcome of Apply are Python's.
 */
function ConfigurationForm({ view, stale }: { view: ConfigurationViewModel; stale: Stale }) {
  const client = useQueryClient()
  const [draft, setDraft] = useDraft()
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<PageNotice | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set())
  const [browsing, setBrowsing] = useState<ConfigFieldView | null>(null)

  const fields = useMemo(() => fieldsByKey(view), [view])
  const mode = formMode(fields, draft)
  const staleDraft = draft !== null && draft.base !== view.version

  const open = useCallback((titles: string[]) => {
    setOpened((prev) => new Set([...prev, ...titles]))
  }, [])

  const edit = useCallback((field: ConfigFieldView, value: ConfigValue) => {
    setDraft(editDraft(draft, view, field, value))
    setErrors((prev) => {
      if (!(field.key in prev)) return prev
      const next = { ...prev }
      delete next[field.key]
      return next
    })
  }, [draft, view, setDraft])

  /** Hold `answer`'s view as the current one (an accepted change, or the view a stale answer carries). */
  const adopt = useCallback((answer: ConfigurationResponse, current: ConfigurationViewModel) => {
    client.setQueryData<ConfigurationResponse>(keys.config, { epoch: answer.epoch, view: current, notice: null, refusal: null, stale: null })
  }, [client])

  const apply = useCallback(async () => {
    const values = requestValues(view, draft)
    const refused = numberRefusals(view, values)
    if (Object.keys(refused).length > 0) {
      setErrors(refused)
      open(groupsHolding(view, Object.keys(refused)))
      setNotice({ kind: 'refusal', refusal: { title: WORDS.invalidTitle, message: WORDS.invalidMessage, level: 'danger' }, lines: Object.values(refused) })
      return
    }
    setPending(true)
    setNotice(null)
    try {
      const { status, body } = await api.configApply(draft?.base ?? view.version, values)
      if (status !== 409 && body.view) {
        adopt(body, body.view)
        setDraft(null)
        setErrors({})
        setNotice(body.notice ? { kind: 'notice', notice: body.notice } : null)
      } else if (body.stale) {
        adopt(body, body.stale.view)
        setDraft(null)
        setErrors({})
        setNotice({ kind: 'stale', message: body.stale.message })
      } else if (body.refusal) {
        setErrors(body.refusal.fields)
        open(groupsHolding(view, Object.keys(body.refusal.fields)))
        setNotice({ kind: 'refusal', refusal: body.refusal })
      } else {
        throw new Error('an answer without a view, a refusal or a stale view')
      }
    } catch (error) {
      setNotice(error instanceof ApiError && error.status === 403
        ? { kind: 'denied', sentence: error.detail, reload: error.reload }
        : { kind: 'failed' })
    } finally {
      setPending(false)
    }
  }, [view, draft, open, adopt, setDraft])

  const polite = notice?.kind === 'notice' ? noticeBox(notice, () => setNotice(null)) : null
  const assertive = notice !== null && notice.kind !== 'notice' ? noticeBox(notice, () => setNotice(null)) : null
  const pinnedStyle = configLevelStyle('info')
  const staleStyle = configLevelStyle('warning')

  return (
    <>
      {stale !== null && <div><StaleMark receivedAt={stale.receivedAt} /></div>}
      <div className="nm-config-status">
        <span><strong>{WORDS.current}</strong>{view.source_name}</span>
        {draft !== null && <span className="nm-config-badge nm-config-modified">{WORDS.modified}</span>}
      </div>
      {view.run_pinned && view.pinned_note && (
        <p className="nm-config-banner" style={{ background: pinnedStyle.bg, borderColor: pinnedStyle.border, color: pinnedStyle.fg }}>
          <pinnedStyle.Icon size={16} aria-hidden="true" className="nm-config-sentence-icon" />
          <span>{view.pinned_note}</span>
        </p>
      )}
      <div role="status" aria-live="polite" className="nm-config-live">
        {staleDraft && (
          <p className="nm-config-banner" style={{ background: staleStyle.bg, borderColor: staleStyle.border, color: staleStyle.fg }}>
            <staleStyle.Icon size={16} aria-hidden="true" className="nm-config-sentence-icon" />
            <span>{WORDS.staleDraft}</span>
          </p>
        )}
      </div>
      <p className="nm-config-results">
        <span>{OWN_WORDS.resultsFolder}</span> <code>{view.derived_results_folder}</code>
      </p>

      {/* While Apply is answered the fields wait: its answer replaces the
          draft, so an edit made meanwhile would be lost. */}
      <fieldset className="nm-config-fieldset" disabled={pending}>
      {view.groups.map((group) => (
        <FieldGroup
          key={group.title}
          title={group.title}
          note={group.note}
          tooltip={group.tooltip}
          advanced={group.advanced}
          open={opened.has(group.title)}
          onToggle={() => setOpened((prev) => {
            const next = new Set(prev)
            if (!next.delete(group.title)) next.add(group.title)
            return next
          })}
        >
          <div className="nm-config-fields">
            {group.fields.filter((f) => isShown(f, fields, draft)).map((f) => {
              const state = fieldState(f, mode)
              return (
                <Field
                  key={f.key}
                  field={f}
                  value={state.held ?? draftValue(f, draft)}
                  enabled={state.enabled}
                  help={state.help}
                  noteShown={!f.note_follows.some((key) => draft !== null && key in draft.values)}
                  error={errors[f.key] ?? null}
                  onChange={(value) => edit(f, value)}
                  onBrowse={() => setBrowsing(f)}
                />
              )
            })}
          </div>
        </FieldGroup>
      ))}
      <FieldGroup
        title={WORDS.databaseTitle}
        note={WORDS.databaseNote}
        tooltip={null}
        advanced
        open={opened.has(WORDS.databaseTitle)}
        onToggle={() => setOpened((prev) => {
          const next = new Set(prev)
          if (!next.delete(WORDS.databaseTitle)) next.add(WORDS.databaseTitle)
          return next
        })}
      >
        {null}
      </FieldGroup>
      </fieldset>

      <div className="nm-config-actions">
        <Button size="md" title={WORDS.applyTitle} disabled={pending} loading={pending}
          leftSection={<IconCheck size={16} aria-hidden="true" />} onClick={() => void apply()}>
          {WORDS.apply}
        </Button>
        <p className="nm-config-help">{WORDS.footnote}</p>
      </div>
      <div className="nm-config-notices">
        <div role="status" aria-live="polite" aria-label={OWN_WORDS.notices}>{polite}</div>
        <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.notices}>{assertive}</div>
      </div>

      {browsing !== null && (
        <FolderDialog
          field={browsing.key}
          start={(() => {
            const typed = draftValue(browsing, draft)
            return typeof typed === 'string' && typed.trim() !== '' && typed !== browsing.value_text ? typed : undefined
          })()}
          onClose={() => setBrowsing(null)}
          onSelect={(path) => {
            edit(browsing, path)
            setBrowsing(null)
          }}
        />
      )}
    </>
  )
}

/**
 * The Configuration page, from GET /config: the form of the current
 * configuration version, rendered from Python's view, and Apply. The view
 * follows `config.changed`; unsaved edits are the page's draft, marked when
 * the configuration has since changed elsewhere.
 */
export function ConfigurationPage() {
  const query = useConfiguration()
  // The read guard's refusal (403) states why; asking again cannot help.
  const refused = query.error instanceof ApiError && query.error.status === 403
  const errorText = query.error instanceof ApiError && query.error.detail !== null ? query.error.detail : OWN_WORDS.configError
  return (
    <div className="nm-config">
      <h1 className="nm-config-title">{WORDS.page}</h1>
      <p className="nm-config-help">{WORDS.intro}</p>
      {/* The form places its own "Not current" mark: a frame that wrapped it
          while stale would mount it anew and lose its open groups, sentences,
          notice and the Apply in flight. */}
      <QueryFrame query={query} errorText={errorText} retry={!refused} marksStale>
        {(d, stale) => (d.view
          ? <ConfigurationForm view={d.view} stale={stale} />
          : <StateFrame state="error" errorText={d.refusal?.message ?? OWN_WORDS.configError}>{null}</StateFrame>)}
      </QueryFrame>
    </div>
  )
}
