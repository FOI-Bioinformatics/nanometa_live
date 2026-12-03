import { Button, Modal } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { IconAlertTriangle, IconTrash } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { api, type ConfigPresetView } from '../api/client'
import { keys, useConfigPresets } from '../api/queries'
import { NoticeRegions } from './notices'
import { failureOf, outcomeOf, type PageNotice } from './outcome'
import { OWN_WORDS, WORDS } from './words'

/** One saved configuration: its label and date as Python lists them, Load, and Delete where Python allows it. */
function PresetItem({ preset, waiting, onLoad, onDelete }: {
  preset: ConfigPresetView; waiting: boolean; onLoad: () => void; onDelete: () => void
}) {
  const nameId = useId()
  return (
    <li className="nm-config-preset">
      <div className="nm-config-preset-text">
        <strong id={nameId}>{preset.label}</strong>
        <span className="nm-config-help">{WORDS.created(preset.saved_at)}</span>
      </div>
      <div className="nm-config-preset-actions">
        <Button size="xs" disabled={waiting} aria-describedby={nameId} onClick={onLoad}>{WORDS.loadOne}</Button>
        {preset.deletable && (
          <Button size="xs" variant="default" disabled={waiting} aria-label={WORDS.deleteOne} title={WORDS.deleteOne}
            aria-describedby={nameId} onClick={onDelete}>
            <IconTrash size={14} aria-hidden="true" />
          </Button>
        )}
      </div>
    </li>
  )
}

export interface LoadDialogProps {
  /** True while the load this dialog asked for is unanswered: every Load and Delete waits. */
  waiting: boolean
  /** Load the saved configuration `name`; the page sends it and closes the dialog with the answer. */
  onLoad: (name: string) => void
  onClose: () => void
}

/**
 * The Load dialog (Dash's load-config-modal): the saved configurations by
 * the label and date Python lists (GET /config/presets; names and dates
 * only, no path), each with Load, and Delete for those Python marks
 * deletable. The list is asked for each time the dialog opens and after a
 * delete, since another tab's Save moves no configuration version. A
 * delete's answer is stated in the dialog, which stays open.
 */
export function LoadDialog({ waiting, onLoad, onClose }: LoadDialogProps) {
  const client = useQueryClient()
  const query = useConfigPresets(true)
  const [deleting, setDeleting] = useState(false)
  const [notice, setNotice] = useState<PageNotice | null>(null)
  const busy = waiting || deleting

  const remove = async (name: string) => {
    setDeleting(true)
    setNotice(null)
    try {
      setNotice(outcomeOf(await api.configPresetDelete(name)).notice)
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setDeleting(false)
      void client.invalidateQueries({ queryKey: keys.configPresets })
    }
  }

  const listing = query.data
  let content
  if (listing === undefined) {
    content = <p className="nm-config-help">{query.isError ? OWN_WORDS.presetsError : WORDS.loadWaiting}</p>
  } else if (listing.error !== null) {
    content = <p className="nm-config-help">{listing.error}</p>
  } else if (listing.presets.length === 0) {
    content = <p className="nm-config-help">{WORDS.loadNone}</p>
  } else {
    content = (
      <ul className="nm-config-preset-list" aria-label={OWN_WORDS.presetList}>
        {listing.presets.map((p) => (
          <PresetItem key={p.name} preset={p} waiting={busy}
            onLoad={() => onLoad(p.name)} onDelete={() => void remove(p.name)} />
        ))}
      </ul>
    )
  }
  return (
    <Modal opened onClose={onClose} title={WORDS.loadTitle} size="lg" withCloseButton={false}
      closeOnClickOutside={!waiting} closeOnEscape={!waiting}>
      <div aria-busy={query.isFetching || undefined}>{content}</div>
      <NoticeRegions notice={notice} label={OWN_WORDS.dialogNotices} onDismiss={() => setNotice(null)} />
      <div className="nm-config-dialog-actions">
        <Button size="sm" variant="default" disabled={waiting} onClick={onClose}>{WORDS.loadClose}</Button>
      </div>
    </Modal>
  )
}

export interface SaveDialogProps {
  /** The name the box starts with: the configuration's run name, as Dash's. */
  initialName: string
  /** Called with the server's notice once the configuration was saved. */
  onSaved: (notice: PageNotice | null) => void
  onClose: () => void
}

/**
 * The Save dialog (Dash's save-config-modal): a name, then POST
 * /config/presets. Python saves the applied configuration under the name it
 * makes of the text (a blank text is its dated default) and refuses
 * "last-session"; a refusal is stated beside the name and the dialog stays
 * open. Saving changes nothing on the page.
 */
export function SaveDialog({ initialName, onSaved, onClose }: SaveDialogProps) {
  const client = useQueryClient()
  const [name, setName] = useState(initialName)
  const [pending, setPending] = useState(false)
  const [refused, setRefused] = useState<string | null>(null)
  const [notice, setNotice] = useState<PageNotice | null>(null)
  const inputId = useId()
  const refusedId = useId()

  const save = async () => {
    setPending(true)
    setNotice(null)
    setRefused(null)
    try {
      const outcome = outcomeOf(await api.configPresetSave(name))
      if (outcome.view !== null) {
        void client.invalidateQueries({ queryKey: keys.configPresets })
        onSaved(outcome.notice)
        return
      }
      if (outcome.notice?.kind === 'refusal') setRefused(outcome.notice.refusal.message)
      else setNotice(outcome.notice)
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setPending(false)
    }
  }

  return (
    <Modal opened onClose={onClose} title={WORDS.saveTitle} withCloseButton={false}
      closeOnClickOutside={!pending} closeOnEscape={!pending}>
      <form onSubmit={(e) => { e.preventDefault(); if (!pending) void save() }}>
        <label htmlFor={inputId} className="nm-config-label">{WORDS.saveName}</label>
        <input
          id={inputId}
          type="text"
          className="nm-config-input"
          value={name}
          placeholder={WORDS.savePlaceholder}
          spellCheck={false}
          disabled={pending}
          aria-invalid={refused !== null || undefined}
          aria-describedby={refused !== null ? refusedId : undefined}
          onChange={(e) => {
            setName(e.currentTarget.value)
            setRefused(null)
          }}
        />
        <div role="alert" aria-live="assertive">
          {refused !== null && (
            <p id={refusedId} className="nm-config-sentence nm-config-error">
              <IconAlertTriangle size={14} aria-hidden="true" className="nm-config-sentence-icon" />
              <span>{refused}</span>
            </p>
          )}
        </div>
        <NoticeRegions notice={notice} label={OWN_WORDS.dialogNotices} onDismiss={() => setNotice(null)} />
        <div className="nm-config-dialog-actions">
          <Button type="submit" size="sm" disabled={pending} loading={pending}>{WORDS.saveConfirm}</Button>
          <Button size="sm" variant="default" disabled={pending} onClick={onClose}>{WORDS.saveCancel}</Button>
        </div>
      </form>
    </Modal>
  )
}
