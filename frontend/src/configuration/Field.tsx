import { Button, VisuallyHidden } from '@mantine/core'
import { IconAlertTriangle, IconFolderOpen, IconInfoCircle } from '@tabler/icons-react'
import { useEffect, useId, useState, type ReactNode } from 'react'

import type { ConfigFieldView, ConfigValue } from '../api/client'
import { useConfigPathCheck } from '../api/queries'
import { configLevelStyle } from '../theme/tone'
import { WORDS } from './words'

/** How long typing must pause before a path is checked (GET /config/path-check). */
export const PATH_CHECK_PAUSE_MS = 400

export interface FieldProps {
  field: ConfigFieldView
  /** The value the form holds (the draft's, the mode's held value, or the view's). */
  value: ConfigValue
  enabled: boolean
  /** The help of the form's processing mode (Python's `by_mode`), else the field's. */
  help: string | null
  /** The sentence a refusal gave this field, or null. */
  error: string | null
  /** False while the draft edits a field Python's note describes (`note_follows`). */
  noteShown?: boolean
  onChange: (value: ConfigValue) => void
  /** Open the folder dialog for this field (fields that offer one). */
  onBrowse: () => void
}

/** A sentence beside a field, in the colour and icon of its level. */
function Sentence({ id, level, text }: { id: string; level: string; text: string }) {
  const style = configLevelStyle(level)
  return (
    <p id={id} className="nm-config-sentence" style={{ color: style.fg }}>
      <style.Icon size={14} aria-hidden="true" className="nm-config-sentence-icon" />
      <span>{text}</span>
    </p>
  )
}

/**
 * One field's frame: its label (with the required mark, Python's badge and
 * tooltip), the control, and below it the help, the note, the path feedback
 * and a refusal. Every one of these sentences describes the control
 * (aria-describedby), so a screen reader reads them with it.
 */
function FieldFrame({ field, help, error, feedback, control, noteShown = true }: {
  field: ConfigFieldView
  help: string | null
  error: string | null
  noteShown?: boolean
  feedback?: { level: string; sentence: string } | null
  control: (id: string, describedBy: string | undefined) => ReactNode
}) {
  const id = useId()
  const parts: [string, ReactNode][] = []
  if (help) parts.push([`${id}-help`, <p key="help" id={`${id}-help`} className="nm-config-help">{help}</p>])
  if (field.tooltip) parts.push([`${id}-tip`, <VisuallyHidden key="tip" id={`${id}-tip`}>{field.tooltip}</VisuallyHidden>])
  if (field.note && noteShown) {
    parts.push([`${id}-note`, <Sentence key="note" id={`${id}-note`} level={field.note_level ?? 'info'} text={field.note} />])
  }
  if (feedback) parts.push([`${id}-check`, <Sentence key="check" id={`${id}-check`} level={feedback.level} text={feedback.sentence} />])
  if (error) {
    parts.push([`${id}-error`, (
      <p key="error" id={`${id}-error`} className="nm-config-sentence nm-config-error">
        <IconAlertTriangle size={14} aria-hidden="true" className="nm-config-sentence-icon" />
        <span>{error}</span>
      </p>
    )])
  }
  const describedBy = parts.length > 0 ? parts.map(([partId]) => partId).join(' ') : undefined
  return (
    <div className="nm-config-field" data-field={field.key}>
      <div className="nm-config-label-row">
        <label htmlFor={id} className="nm-config-label">{field.label}</label>
        {field.required && <span aria-hidden="true" className="nm-config-required">*</span>}
        {field.badge && <span className="nm-config-badge">{field.badge}</span>}
        {field.tooltip && (
          <span className="nm-config-tip" title={field.tooltip}><IconInfoCircle size={14} aria-hidden="true" /></span>
        )}
      </div>
      {control(id, describedBy)}
      {parts.map(([, node]) => node)}
    </div>
  )
}

function TextControl({ id, describedBy, field, value, enabled, invalid, onChange, numeric }: {
  id: string; describedBy: string | undefined; field: ConfigFieldView; value: string; enabled: boolean
  invalid: boolean; onChange: (value: string) => void; numeric?: boolean
}) {
  return (
    <input
      id={id}
      type="text"
      className="nm-config-input"
      value={value}
      placeholder={field.placeholder ?? undefined}
      disabled={!enabled}
      aria-required={field.required || undefined}
      aria-invalid={invalid || undefined}
      aria-describedby={describedBy}
      inputMode={numeric ? (field.kind === 'decimal' ? 'decimal' : 'numeric') : undefined}
      spellCheck={false}
      onChange={(e) => onChange(e.currentTarget.value)}
    />
  )
}

/** The text a path field holds once typing has paused for PATH_CHECK_PAUSE_MS. */
function usePaused(text: string): string {
  const [paused, setPaused] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setPaused(text), PATH_CHECK_PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text])
  return paused
}

/** A path: typed or chosen with the folder dialog, with Python's feedback after a pause in typing. */
function PathField(props: FieldProps) {
  const { field, value, enabled, help, error, onChange, onBrowse } = props
  const text = typeof value === 'string' ? value : ''
  const paused = usePaused(text)
  const check = useConfigPathCheck(field.key, paused, paused.trim() !== '')
  // Only the answer about the text in the field: none while typing goes on.
  const feedback = paused.trim() === '' || paused !== text ? null : check.data?.feedback ?? null
  return (
    <FieldFrame
      field={field}
      help={help}
      error={error}
      noteShown={props.noteShown}
      feedback={feedback}
      control={(id, describedBy) => (
        <div className="nm-config-path">
          <TextControl id={id} describedBy={describedBy} field={field} value={text} enabled={enabled}
            invalid={error !== null} onChange={onChange} />
          {field.browse && (
            <Button size="xs" variant="default" disabled={!enabled} onClick={onBrowse}
              aria-label={`${WORDS.browse} ${field.label}`}
              leftSection={<IconFolderOpen size={14} aria-hidden="true" />}>
              {WORDS.browse}
            </Button>
          )}
        </div>
      )}
    />
  )
}

/** One field of the form, drawn by its kind. */
export function Field(props: FieldProps) {
  const { field, value, enabled, help, error, onChange } = props
  const invalid = error !== null
  if (field.kind === 'path' || (field.kind === 'source' && field.options.length === 0)) return <PathField {...props} />
  if (field.kind === 'switch') {
    return (
      <FieldFrame field={field} help={help} error={error} noteShown={props.noteShown} control={(id, describedBy) => (
        <input
          id={id}
          type="checkbox"
          role="switch"
          className="nm-config-switch"
          checked={value === true}
          disabled={!enabled}
          aria-describedby={describedBy}
          onChange={(e) => onChange(e.currentTarget.checked)}
        />
      )} />
    )
  }
  if (field.kind === 'choice' || field.kind === 'source') {
    return (
      <FieldFrame field={field} help={help} error={error} noteShown={props.noteShown} control={(id, describedBy) => (
        <select
          id={id}
          className="nm-config-input"
          value={String(value)}
          disabled={!enabled}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          onChange={(e) => onChange(e.currentTarget.value)}
        >
          {field.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      )} />
    )
  }
  if (field.kind === 'multi') {
    const chosen = Array.isArray(value) ? value : []
    return (
      <FieldFrame field={field} help={help} error={error} noteShown={props.noteShown} control={(id, describedBy) => (
        <select
          id={id}
          multiple
          className="nm-config-input nm-config-multi"
          size={Math.min(Math.max(field.options.length, 2), 6)}
          value={chosen}
          disabled={!enabled}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          onChange={(e) => onChange([...e.currentTarget.selectedOptions].map((o) => o.value))}
        >
          {field.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      )} />
    )
  }
  const numeric = field.kind === 'integer' || field.kind === 'integer_or_empty' || field.kind === 'decimal'
  return (
    <FieldFrame field={field} help={help} error={error} noteShown={props.noteShown} control={(id, describedBy) => (
      <TextControl id={id} describedBy={describedBy} field={field} value={typeof value === 'string' ? value : String(value)}
        enabled={enabled} invalid={invalid} onChange={onChange} numeric={numeric} />
    )} />
  )
}
