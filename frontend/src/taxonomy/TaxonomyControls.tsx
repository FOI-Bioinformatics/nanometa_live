import { Button, Checkbox, VisuallyHidden } from '@mantine/core'
import { useId, useState, type FormEvent } from 'react'

import type { TaxonomyResponse, TaxonomySettingsText } from '../api/client'
import { Disclosure } from './Disclosure'
import {
  COLOR_OPTIONS, DOMAIN_OPTIONS, HEIGHT_OPTIONS, LEVEL_OPTIONS, MAX_TAXA_OPTIONS, OWN_WORDS, PRESET_LABELS,
  VIEW_OPTIONS, WORDS,
} from './words'

type View = TaxonomyResponse['view']
type Settings = View['settings']

export interface TaxonomyControlsProps {
  /** The settings the server applied to the chart shown (C6: shown, not the URL's text). */
  settings: Settings
  /** Each preset's levels, as the server sends them. */
  presets: View['presets']
  /** The minimum-reads input's placeholder, as the server words it. */
  hint: string
  /** Write these settings into the URL; undefined removes one. */
  onChange: (patch: TaxonomySettingsText) => void
  /** True while the chart of other settings is requested and these settings' answer is shown. */
  updating: boolean
  advancedOpen: boolean
  onAdvancedToggle: () => void
}

/** The server reads at most nine digits (normalise_taxonomy_settings). */
const MAX_DIGITS = 9

/**
 * Why `text` is refused as the minimum number of reads, or null when it is a
 * whole number of at least 1 written in at most nine digits.
 */
function minReadsProblem(text: string): string | null {
  const t = text.trim()
  if (!/^\d+$/.test(t) || /^0+$/.test(t)) return OWN_WORDS.minReadsNotWhole
  if (t.length > MAX_DIGITS) return OWN_WORDS.minReadsTooLong
  return null
}

function SelectField<V extends string | number>({ label, hint, value, options, onChange }: {
  label: string
  hint?: string
  value: V
  options: readonly { value: V; label: string }[]
  onChange: (value: string) => void
}) {
  const id = useId()
  const hintId = useId()
  return (
    <div className="nm-tax-field">
      <label htmlFor={id} className="nm-tax-label">{label}</label>
      <select
        id={id}
        className="nm-tax-select"
        value={String(value)}
        aria-describedby={hint === undefined ? undefined : hintId}
        onChange={(e) => onChange(e.currentTarget.value)}
      >
        {options.map((o) => <option key={String(o.value)} value={String(o.value)}>{o.label}</option>)}
      </select>
      {hint === undefined ? null : <small id={hintId} className="nm-tax-muted">{hint}</small>}
    </div>
  )
}

function CheckboxField<V extends string>({ legend, hint, value, options, onChange, updating }: {
  legend: string
  hint?: string
  value: readonly V[]
  options: readonly { value: V; label: string }[]
  onChange: (next: V[]) => void
  updating: boolean
}) {
  const hintId = useId()
  // The list last requested, and the answer it was requested on. Only while
  // a request is in flight and that answer is still the one shown, a second
  // click builds on the requested list, not on the applied one, so no click
  // is dropped, and the boxes show it. Otherwise the boxes show what the
  // server applied (C6): a new answer (a new `value` array) ends it, and so
  // does an answer shown without a request, such as the cached earlier
  // answer that history Back shows, which is the very array `on` holds.
  const [pending, setPending] = useState<{ on: readonly V[]; list: V[] } | null>(null)
  const shown = updating && pending !== null && pending.on === value ? pending.list : value
  const toggle = (v: V, on: boolean) => {
    // In the options' order, so that the URL reads broadest first.
    const next = options.map((o) => o.value).filter((o) => (o === v ? on : shown.includes(o)))
    setPending({ on: value, list: next })
    onChange(next)
  }
  return (
    <fieldset className="nm-tax-fieldset" aria-describedby={hint === undefined ? undefined : hintId}>
      <legend className="nm-tax-label">{legend}</legend>
      <div className="nm-tax-checks">
        {options.map((o) => (
          <Checkbox
            key={o.value}
            value={o.value}
            label={o.label}
            checked={shown.includes(o.value)}
            onChange={(e) => toggle(o.value, e.currentTarget.checked)}
          />
        ))}
      </div>
      {hint === undefined ? null : <small id={hintId} className="nm-tax-muted">{hint}</small>}
    </fieldset>
  )
}

/**
 * The minimum number of reads: an input whose edits wait for Apply, as in
 * the current interface. Apply writes the URL only for a whole number of at
 * least 1 in at most nine digits, and says why it refuses anything else. The
 * input starts from the applied minimum and is reset when that changes.
 */
function MinReads({ applied, hint, onApply }: { applied: number; hint: string; onApply: (text: string) => void }) {
  const [text, setText] = useState(String(applied))
  const [problem, setProblem] = useState<string | null>(null)
  const id = useId()
  const hintId = useId()
  const problemId = useId()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const why = minReadsProblem(text)
    setProblem(why)
    if (why === null) onApply(text.trim())
  }
  return (
    <form className="nm-tax-field" onSubmit={submit} noValidate>
      <label htmlFor={id} className="nm-tax-label">{WORDS.minReads}</label>
      <div className="nm-tax-apply">
        <input
          id={id}
          type="text"
          inputMode="numeric"
          className="nm-tax-input"
          value={text}
          placeholder={hint}
          aria-invalid={problem === null ? undefined : true}
          aria-describedby={problem === null ? hintId : `${problemId} ${hintId}`}
          onChange={(e) => setText(e.currentTarget.value)}
        />
        <Button type="submit">{WORDS.apply}</Button>
      </div>
      {problem === null ? null : <small id={problemId} className="nm-tax-problem" role="alert">{problem}</small>}
      <small id={hintId} className="nm-tax-muted">{WORDS.minReadsHint}</small>
    </form>
  )
}

/** The presets the server offers, in the current interface's order, then Custom. */
function presetOptions(presets: View['presets']): { value: string; label: string }[] {
  const known = PRESET_LABELS.filter((p) => p.value === 'custom' || p.value in presets)
  const named = new Set<string>(PRESET_LABELS.map((p) => p.value))
  const other = Object.keys(presets).filter((k) => !named.has(k)).map((k) => ({ value: k, label: k }))
  const custom = known.filter((p) => p.value === 'custom')
  return [...known.filter((p) => p.value !== 'custom'), ...other, ...custom]
}

function levelLabel(code: string): string {
  return LEVEL_OPTIONS.find((o) => o.value === code)?.label ?? code
}

/**
 * The page's settings, in the order of the current interface: the view and
 * the colour; the minimum, the cap and the height; then the advanced
 * settings (domains and levels), closed at first. Each control shows the
 * setting the server applied; every control except the minimum writes the
 * URL at once.
 */
export function TaxonomyControls({ settings, presets, hint, onChange, updating, advancedOpen, onAdvancedToggle }: TaxonomyControlsProps) {
  const levelsId = useId()
  const viewName = useId()
  const custom = settings.preset === 'custom'
  return (
    <div className="nm-tax-controls">
      <div className="nm-tax-row">
        <fieldset className="nm-tax-fieldset nm-tax-views">
          <VisuallyHidden component="legend">{OWN_WORDS.viewChoice}</VisuallyHidden>
          {VIEW_OPTIONS.map((o) => (
            <label key={o.value} className="nm-tax-radio">
              <input
                type="radio"
                name={viewName}
                value={o.value}
                checked={settings.view === o.value}
                onChange={() => onChange({ view: o.value })}
              />
              {o.label}
            </label>
          ))}
        </fieldset>
        <SelectField label={WORDS.colorBy} value={settings.color} options={COLOR_OPTIONS}
          onChange={(v) => onChange({ color: v })} />
      </div>
      <div className="nm-tax-row">
        {/* Reset to what the server applied whenever that changes. */}
        <MinReads key={settings.min_reads} applied={settings.min_reads} hint={hint}
          onApply={(text) => onChange({ min_reads: text })} />
        <SelectField label={WORDS.maxTaxa} hint={WORDS.maxTaxaHint} value={settings.max_taxa} options={MAX_TAXA_OPTIONS}
          onChange={(v) => onChange({ max_taxa: v })} />
        <SelectField label={WORDS.height} hint={WORDS.heightHint} value={settings.height} options={HEIGHT_OPTIONS}
          onChange={(v) => onChange({ height: v })} />
      </div>
      <Disclosure title={WORDS.advanced} level={3} open={advancedOpen} onToggle={onAdvancedToggle}>
        {() => (
          <div className="nm-tax-row nm-tax-advanced">
            <CheckboxField
              legend={WORDS.domains}
              hint={WORDS.domainsHint}
              value={settings.domains}
              options={DOMAIN_OPTIONS}
              updating={updating}
              // None or all means all: the parameter is then left out.
              onChange={(next) => onChange({
                domains: next.length === 0 || next.length === DOMAIN_OPTIONS.length ? undefined : next.join(','),
              })}
            />
            <div className="nm-tax-levels">
              <h4 className="nm-tax-label">{WORDS.levelsHeading}</h4>
              <SelectField
                label={WORDS.presetViews}
                hint={WORDS.presetHint}
                value={settings.preset}
                options={presetOptions(presets)}
                // Custom keeps the levels drawn, as the current interface keeps them.
                onChange={(v) => onChange(v === 'custom'
                  ? { preset: v, levels: settings.levels.join(',') }
                  : { preset: v, levels: undefined })}
              />
              {custom ? (
                <CheckboxField
                  legend={WORDS.individualLevels}
                  hint={WORDS.levelsHint}
                  value={settings.levels}
                  options={LEVEL_OPTIONS}
                  updating={updating}
                  onChange={(next) => onChange({ levels: next.length === 0 ? undefined : next.join(',') })}
                />
              ) : (
                <div className="nm-tax-field">
                  <span id={levelsId} className="nm-tax-label">{WORDS.individualLevels}</span>
                  <ul aria-labelledby={levelsId} className="nm-tax-applied-levels">
                    {settings.levels.map((code) => <li key={code}>{levelLabel(code)}</li>)}
                  </ul>
                  <small className="nm-tax-muted">{WORDS.levelsHint}</small>
                </div>
              )}
            </div>
          </div>
        )}
      </Disclosure>
    </div>
  )
}
