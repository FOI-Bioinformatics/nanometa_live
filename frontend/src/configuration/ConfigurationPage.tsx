import './configuration.css'

import { Button } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { IconArrowBackUp, IconCheck, IconDeviceFloppy, IconFolderOpen } from '@tabler/icons-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  api, ApiError, type ConfigFieldView, type ConfigurationResponse, type ConfigurationViewModel,
  type ConfigValue, type WriteAnswer,
} from '../api/client'
import { keys, useConfiguration } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { StaleMark, StateFrame, type Stale } from '../components/StateFrame'
import { configLevelStyle } from '../theme/tone'
import { useDraft } from './draft'
import { Field } from './Field'
import { FieldGroup } from './FieldGroup'
import { FolderDialog } from '../components/FolderDialog'
import {
  draftValue, editDraft, fieldsByKey, fieldState, formMode, isShown, numberRefusals, requestValues,
} from './form'
import { NoticeRegions } from './notices'
import { failureOf, outcomeOf, type PageNotice } from './outcome'
import { LoadDialog, SaveDialog } from './PresetDialogs'
import { ResetDialog } from './ResetDialog'
import { OWN_WORDS, WORDS } from './words'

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
  const [dialog, setDialog] = useState<'reset' | 'load' | 'save' | null>(null)

  const fields = useMemo(() => fieldsByKey(view), [view])
  const mode = formMode(fields, draft)
  // A draft is stale when the configuration changed elsewhere since its
  // first edit: Python's edit version, which the offline switch does not move.
  const staleDraft = draft !== null && draft.base !== view.edit_version

  // The control that opened a dialog takes the focus back when it closes:
  // the Load, Save and folder dialogs mount already open, so the dialog's
  // own focus return never records the control.
  const returnTo = useRef<HTMLElement | null>(null)
  const remember = () => {
    returnTo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
  }
  const anyOpen = dialog !== null || browsing !== null
  useEffect(() => {
    if (anyOpen || returnTo.current === null) return
    const target = returnTo.current
    returnTo.current = null
    if (target.isConnected) target.focus()
  }, [anyOpen])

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

  /**
   * Send a write that answers with a configuration view, and take its
   * answer: an accepted change's or a stale answer's view becomes the
   * current one and the draft goes; a refusal's sentences go beside their
   * fields. The form waits until the answer.
   */
  const send = useCallback(async (write: () => Promise<WriteAnswer<ConfigurationResponse>>) => {
    setPending(true)
    setNotice(null)
    try {
      const answer = await write()
      const outcome = outcomeOf(answer)
      if (outcome.view !== null) {
        // A read started before the answer would put the earlier view back.
        await client.cancelQueries({ queryKey: keys.config })
        client.setQueryData<ConfigurationResponse>(keys.config,
          { epoch: answer.body.epoch, view: outcome.view, notice: null, refusal: null, stale: null })
        setDraft(null)
        setErrors({})
      } else {
        setErrors(outcome.fields)
        open(groupsHolding(view, Object.keys(outcome.fields)))
      }
      setNotice(outcome.notice)
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setPending(false)
    }
  }, [client, view, open, setDraft])

  const apply = useCallback(async () => {
    const values = requestValues(view, draft)
    const refused = numberRefusals(view, values)
    if (Object.keys(refused).length > 0) {
      setErrors(refused)
      open(groupsHolding(view, Object.keys(refused)))
      setNotice({ kind: 'refusal', refusal: { title: WORDS.invalidTitle, message: WORDS.invalidMessage, level: 'danger' }, lines: Object.values(refused) })
      return
    }
    await send(() => api.configApply(draft?.base ?? view.edit_version, values))
  }, [view, draft, open, send])

  // Reset and Load replace the whole configuration the page shows: they are
  // sent against its version, and the dialog closes with the answer.
  const reset = useCallback(async () => {
    await send(() => api.configReset(view.version))
    setDialog(null)
  }, [view, send])

  const load = useCallback(async (name: string) => {
    await send(() => api.configPresetLoad(name, view.version))
    setDialog(null)
  }, [view, send])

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
      <p className="nm-config-help">{view.offline ? OWN_WORDS.offlineOn : OWN_WORDS.offlineOff}</p>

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
                  onBrowse={() => { remember(); setBrowsing(f) }}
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
        <div className="nm-config-more-actions">
          <Button variant="default" title={WORDS.loadButtonTitle} disabled={pending}
            leftSection={<IconFolderOpen size={16} aria-hidden="true" />} onClick={() => { remember(); setDialog('load') }}>
            {WORDS.load}
          </Button>
          <Button variant="default" title={WORDS.saveButtonTitle} disabled={pending}
            leftSection={<IconDeviceFloppy size={16} aria-hidden="true" />} onClick={() => { remember(); setDialog('save') }}>
            {WORDS.save}
          </Button>
          <Button variant="default" title={WORDS.resetTitle} disabled={pending}
            leftSection={<IconArrowBackUp size={16} aria-hidden="true" />} onClick={() => { remember(); setDialog('reset') }}>
            {WORDS.reset}
          </Button>
        </div>
        <p className="nm-config-help">{WORDS.footnote}</p>
      </div>
      <NoticeRegions notice={notice} label={OWN_WORDS.notices} onDismiss={() => setNotice(null)} />

      <ResetDialog opened={dialog === 'reset'} waiting={pending} onConfirm={() => void reset()}
        onClose={() => setDialog(null)} />
      {dialog === 'load' && (
        <LoadDialog waiting={pending} onLoad={(name) => void load(name)} onClose={() => setDialog(null)} />
      )}
      {dialog === 'save' && (
        <SaveDialog
          initialName={(() => {
            const name = fields.get('analysis_name')?.value_text
            return typeof name === 'string' ? name : ''
          })()}
          onClose={() => setDialog(null)}
          onSaved={(saved) => {
            setNotice(saved)
            setDialog(null)
          }}
        />
      )}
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
