// The Configuration page's draft and what follows from it in the browser:
// which value a field shows, which of Python's mode states applies, whether
// a field is shown, which values Apply sends and which numbers the shared
// grammar refuses before anything is sent. Every word, bound, option and
// mode state is the view's (GET /config); nothing here decides one.

import type { ConfigFieldView, ConfigurationViewModel, ConfigValue } from '../api/client'
import { readNumber, type NumberKind } from './numbers'

export type Values = Record<string, ConfigValue>

/**
 * Unsaved edits: the values typed, and the configuration's edit version they
 * were made on (Python's `edit_version`: the version of the last change
 * other than the offline switch, which a draft's Apply is not refused for).
 */
export interface Draft {
  base: string
  values: Values
}

/** The field whose value is the processing mode that `by_mode` states are keyed by. */
export const MODE_KEY = 'processing_mode'

const NUMBER_KINDS: ReadonlySet<string> = new Set<NumberKind>(['integer', 'integer_or_empty', 'decimal'])

export function isNumberField(field: ConfigFieldView): boolean {
  return NUMBER_KINDS.has(field.kind)
}

export function fieldsByKey(view: ConfigurationViewModel): Map<string, ConfigFieldView> {
  return new Map(view.groups.flatMap((g) => g.fields.map((f) => [f.key, f] as const)))
}

/** The value a field holds in the form: the draft's when edited, else the view's. */
export function draftValue(field: ConfigFieldView, draft: Draft | null): ConfigValue {
  const edited = draft?.values[field.key]
  return edited === undefined ? field.value_text : edited
}

function sameValue(a: ConfigValue, b: ConfigValue): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

/**
 * The draft after `key` was set to `value` in the form of `view`. The draft
 * keeps the edit version its first edit was made on; a value set back to
 * the view's, on that same edit version, is no longer an edit, and a draft
 * without edits is none.
 */
export function editDraft(draft: Draft | null, view: ConfigurationViewModel, field: ConfigFieldView,
  value: ConfigValue): Draft | null {
  const base = draft?.base ?? view.edit_version
  const values = { ...(draft?.values ?? {}) }
  if (base === view.edit_version && sameValue(value, field.value_text)) delete values[field.key]
  else values[field.key] = value
  return Object.keys(values).length === 0 ? null : { base, values }
}

/** The processing mode the form holds: the draft's choice, else the configuration's. */
export function formMode(fields: Map<string, ConfigFieldView>, draft: Draft | null): string {
  const field = fields.get(MODE_KEY)
  return field === undefined ? '' : String(draftValue(field, draft))
}

/**
 * A field's state in the form's processing mode, as Python states it for
 * each mode (`by_mode`); a field whose state does not depend on the mode has
 * the view's own. `held` is the value the mode holds it at (null: its own).
 */
export function fieldState(field: ConfigFieldView, mode: string): { enabled: boolean; help: string | null; held: boolean | null } {
  const state = field.by_mode.find((m) => m.mode === mode)
  if (state === undefined) return { enabled: field.enabled, help: field.help, held: null }
  return { enabled: state.enabled, help: state.help, held: state.value }
}

/** Whether a field is shown: by Python's rule over the form's values (`shown_when`), else as the view says. */
export function isShown(field: ConfigFieldView, fields: Map<string, ConfigFieldView>, draft: Draft | null): boolean {
  const rule = field.shown_when
  if (rule === null) return field.shown
  const other = fields.get(rule.key)
  return other !== undefined && rule.values.includes(String(draftValue(other, draft)))
}

/**
 * The values Apply sends: the edited fields only, without a field the form's
 * processing mode holds disabled (the configuration keeps its value).
 */
export function requestValues(view: ConfigurationViewModel, draft: Draft | null): Values {
  if (draft === null) return {}
  const fields = fieldsByKey(view)
  const mode = formMode(fields, draft)
  const out: Values = {}
  for (const [key, value] of Object.entries(draft.values)) {
    const field = fields.get(key)
    if (field !== undefined && !fieldState(field, mode).enabled) continue
    out[key] = value
  }
  return out
}

/** Whether the shared grammar (numbers.ts) accepts `text` for the number field `field`. */
export function numberAccepted(field: ConfigFieldView, text: string): boolean {
  return readNumber({
    kind: field.kind as NumberKind,
    minimum: field.minimum ?? -Infinity,
    minimumExclusive: field.minimum_exclusive,
    maximum: field.maximum,
  }, text).accepted
}

/**
 * The number fields among `values` whose text the shared grammar refuses,
 * each with the view's sentence for it (`refusal`), in form order.
 */
export function numberRefusals(view: ConfigurationViewModel, values: Values): Record<string, string> {
  const out: Record<string, string> = {}
  for (const field of view.groups.flatMap((g) => g.fields)) {
    const value = values[field.key]
    if (!isNumberField(field) || typeof value !== 'string') continue
    if (!numberAccepted(field, value)) out[field.key] = field.refusal ?? field.label
  }
  return out
}
