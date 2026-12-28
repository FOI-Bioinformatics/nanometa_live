// The edit dialog's form: the values it shows, the values it opened with
// and the values Save sends.

import type { WatchlistEntryValues, WatchlistEntryView } from '../api/client'

/** The dialog's form: a text per field, and the switch's state. */
export type Form = Record<string, string | boolean>

/** The form of an entry's values. */
export function formOf(entry: WatchlistEntryView): Form {
  return {
    common_name: entry.common_name,
    threat_level: entry.threat_level,
    bsl_level: entry.bsl_level === null ? '' : String(entry.bsl_level),
    alert_threshold: String(entry.alert_threshold),
    notes: entry.notes,
    organism_type: entry.organism_type ?? '',
    annotation: entry.annotation,
    enabled: entry.enabled,
  }
}

/**
 * The values the dialog opened with, for the fields it can edit, as the
 * server sent them: the service compares them with the entry's values and
 * refuses a Save when they differ (decision 4 of plan 4d).
 */
export function openedOf(entry: WatchlistEntryView): WatchlistEntryValues {
  const all: WatchlistEntryValues = {
    common_name: entry.common_name,
    threat_level: entry.threat_level,
    bsl_level: entry.bsl_level,
    alert_threshold: entry.alert_threshold,
    notes: entry.notes,
    organism_type: entry.organism_type,
    annotation: entry.annotation,
    enabled: entry.enabled,
  }
  return Object.fromEntries(entry.editable_fields.filter((f) => f in all).map((f) => [f, all[f]]))
}

/**
 * The values Save sends: each editable field as the service takes it. A
 * whole number is sent as a number; any other threshold text is sent as
 * typed, and the service states why it refuses it. No safety level and no
 * organism type are null.
 */
export function fieldsOf(form: Form, editable: readonly string[]): WatchlistEntryValues {
  const text = (name: string) => String(form[name] ?? '')
  const threshold = text('alert_threshold').trim()
  const all: WatchlistEntryValues = {
    common_name: text('common_name'),
    threat_level: text('threat_level'),
    bsl_level: text('bsl_level') === '' ? null : Number(text('bsl_level')),
    alert_threshold: /^\d+$/.test(threshold) ? Number(threshold) : text('alert_threshold'),
    notes: text('notes'),
    organism_type: text('organism_type') === '' ? null : text('organism_type'),
    annotation: text('annotation'),
    enabled: form.enabled === true,
  }
  return Object.fromEntries(editable.filter((f) => f in all).map((f) => [f, all[f]]))
}
