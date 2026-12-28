import { Button, Modal } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { useId, useState } from 'react'

import { api, type WatchlistEntryValues, type WatchlistEntryView, type WatchlistRefusal } from '../api/client'
import { keys } from '../api/queries'
import { fieldsOf, formOf, openedOf, type Form } from './form'
import { NoticeRegions } from './notices'
import { failureOf, type WatchlistNotice } from './outcome'
import { BSL_OPTIONS, ORGANISM_TYPE_OPTIONS, OWN_WORDS, THREAT_OPTIONS, WORDS } from './words'

export interface EditDialogProps {
  entry: WatchlistEntryView
  onClose: () => void
  /** The change was saved: the server's sentence. */
  onSaved: (sentence: string) => void
}

/**
 * The edit dialog of one entry, in Dash's words (watchlist-edit-modal). It
 * keeps the values it opened with and sends them with the edited fields. A
 * Save refused because the entry changed since the dialog opened refills the
 * form with the entry as the server holds it now, keeps the dialog open and
 * states the server's sentence; a second Save is checked against those
 * values. Any other refusal keeps the edits and states why. After a Save the
 * dialog waits until the page was read again, then closes.
 */
export function EditDialog({ entry, onClose, onSaved }: EditDialogProps) {
  const client = useQueryClient()
  const id = useId()
  const [shown, setShown] = useState(entry)
  const [form, setForm] = useState<Form>(() => formOf(entry))
  const [opened, setOpened] = useState<WatchlistEntryValues>(() => openedOf(entry))
  const [waiting, setWaiting] = useState(false)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)
  const editable = new Set(shown.editable_fields)
  const set = (name: string, value: string | boolean) => setForm((prev) => ({ ...prev, [name]: value }))
  const field = (name: string) => `${id}-${name}`

  const save = async () => {
    setWaiting(true)
    setNotice(null)
    try {
      const answer = await api.watchlistEntryEdit(shown.entry_id, fieldsOf(form, shown.editable_fields), opened)
      if (answer.status !== 409) {
        // The dialog closes once the page was read again, so the table never
        // shows the old values with its controls enabled after a Save.
        await client.invalidateQueries({ queryKey: keys.watchlistAll })
        onSaved((answer.body as { sentence: string }).sentence)
        return
      }
      void client.invalidateQueries({ queryKey: keys.watchlistAll })
      const refusal = answer.body as WatchlistRefusal
      if (refusal.code === 'changed_since_opened' && refusal.current) {
        setShown(refusal.current)
        setForm(formOf(refusal.current))
        setOpened(openedOf(refusal.current))
      }
      setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setWaiting(false)
    }
  }

  const databaseId = shown.mapping_db_taxid ?? shown.db_taxid
  return (
    <Modal opened onClose={onClose} size="lg" centered withCloseButton={false} closeOnClickOutside={!waiting} closeOnEscape={!waiting}
      title={<span className="nm-wl-dialog-title">{WORDS.editTitleModal}</span>}>
      <dl className="nm-wl-ids">
        <div><dt>{WORDS.referenceId}</dt><dd><code>{shown.taxid ?? OWN_WORDS.none}</code></dd></div>
        <div><dt>{WORDS.databaseId}</dt><dd><code>{databaseId ?? OWN_WORDS.none}</code></dd></div>
        <div><dt>{WORDS.nameInDatabase}</dt><dd><em>{shown.mapping_db_name || OWN_WORDS.none}</em></dd></div>
      </dl>
      <fieldset className="nm-wl-fields" disabled={waiting}>
        <div className="nm-wl-field">
          <label htmlFor={field('name')}>{WORDS.scientificName}</label>
          <input id={field('name')} type="text" value={shown.name} disabled readOnly />
        </div>
        {editable.has('common_name') && (
          <div className="nm-wl-field">
            <label htmlFor={field('common_name')}>{WORDS.commonName}</label>
            <input id={field('common_name')} type="text" value={String(form.common_name)}
              onChange={(e) => set('common_name', e.currentTarget.value)} />
          </div>
        )}
        {editable.has('organism_type') && (
          <div className="nm-wl-field">
            <label htmlFor={field('organism_type')}>{WORDS.organismType}</label>
            <select id={field('organism_type')} value={String(form.organism_type)}
              onChange={(e) => set('organism_type', e.currentTarget.value)}>
              <option value="">{WORDS.unspecified}</option>
              {ORGANISM_TYPE_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        )}
        {editable.has('threat_level') && (
          <div className="nm-wl-field">
            <label htmlFor={field('threat_level')}>{WORDS.threatLevel}</label>
            <select id={field('threat_level')} value={String(form.threat_level)}
              onChange={(e) => set('threat_level', e.currentTarget.value)}>
              {THREAT_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        )}
        {editable.has('bsl_level') && (
          <div className="nm-wl-field">
            <label htmlFor={field('bsl_level')} title={WORDS.safetyLevelTitle}>{WORDS.safetyLevel}</label>
            <select id={field('bsl_level')} value={String(form.bsl_level)} onChange={(e) => set('bsl_level', e.currentTarget.value)}>
              {BSL_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        )}
        {editable.has('alert_threshold') && (
          <div className="nm-wl-field">
            <label htmlFor={field('alert_threshold')}>{WORDS.alertThreshold}</label>
            <input id={field('alert_threshold')} type="number" min={1} step={1} value={String(form.alert_threshold)}
              onChange={(e) => set('alert_threshold', e.currentTarget.value)} />
          </div>
        )}
        {editable.has('enabled') && (
          <div className="nm-wl-field">
            <label htmlFor={field('enabled')}>{WORDS.enabled}</label>
            <input id={field('enabled')} type="checkbox" role="switch" className="nm-wl-switch" checked={form.enabled === true}
              onChange={(e) => set('enabled', e.currentTarget.checked)} />
          </div>
        )}
        {editable.has('annotation') && (
          <div className="nm-wl-field nm-wl-field-wide">
            <label htmlFor={field('annotation')} title={WORDS.annotationTitle}>{WORDS.annotation}</label>
            <input id={field('annotation')} type="text" placeholder={WORDS.annotationPlaceholder} value={String(form.annotation)}
              onChange={(e) => set('annotation', e.currentTarget.value)} />
          </div>
        )}
        {editable.has('notes') && (
          <div className="nm-wl-field nm-wl-field-wide">
            <label htmlFor={field('notes')}>{WORDS.notes}</label>
            <textarea id={field('notes')} rows={2} value={String(form.notes)} onChange={(e) => set('notes', e.currentTarget.value)} />
          </div>
        )}
      </fieldset>
      <NoticeRegions notice={notice} label={OWN_WORDS.dialogNotices} onDismiss={() => setNotice(null)} />
      <div className="nm-wl-dialog-actions">
        <Button disabled={waiting} loading={waiting} onClick={() => void save()}>{WORDS.save}</Button>
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.cancel}</Button>
      </div>
    </Modal>
  )
}
