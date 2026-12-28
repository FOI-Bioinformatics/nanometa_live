import { Button, VisuallyHidden } from '@mantine/core'
import { useQueryClient } from '@tanstack/react-query'
import { IconChevronDown, IconChevronRight, IconInfoCircle, IconPlus, IconSearch } from '@tabler/icons-react'
import { useId, useState, type ReactNode } from 'react'

import {
  api, type LookupResult, type WatchlistChanged, type WatchlistDatabase, type WatchlistLookupRecord, type WatchlistLookupResponse,
  type WatchlistRefusal,
} from '../api/client'
import { keys, useWatchlistLookup } from '../api/queries'
import { errorText, type WatchlistJob } from './jobs'
import { JobRegions, NoticeBox, NoticeRegions } from './notices'
import { failureOf, type WatchlistNotice } from './outcome'
import { ORGANISM_TYPE_OPTIONS, OWN_WORDS, THREAT_OPTIONS, WORDS } from './words'

/** The form's texts, as typed. */
interface AddForm {
  name: string
  taxid: string
  db_taxid: string
  threat_level: string
  alert_threshold: string
  organism_type: string
  annotation: string
}

/** Dash's starting values: moderate, a threshold of 10, the rest empty. */
const EMPTY: AddForm = {
  name: '', taxid: '', db_taxid: '', threat_level: 'moderate', alert_threshold: '10', organism_type: '', annotation: '',
}

/** A whole number as a number, an empty text as null, any other text as typed (the server says why it refuses it). */
function numberOrText(text: string): number | string | null {
  const trimmed = text.trim()
  if (trimmed === '') return null
  return /^\d+$/.test(trimmed) ? Number(trimmed) : text
}

/** A lookup's result chosen with Use This: recorded on the species only while the name is still the one it filled in. */
interface Used { name: string; record: WatchlistLookupRecord }

export interface AddSpeciesProps {
  /** The page's lookup job. */
  follow: WatchlistJob
  /** The databases ticked in the Databases choice. */
  databases: WatchlistDatabase[]
  /** True while another write of the page is answered: Add waits. */
  waiting: boolean
}

function Field({ id, label, tip, children }: { id: string; label: string; tip?: string; children: ReactNode }) {
  return (
    <div className="nm-wl-field">
      <label htmlFor={id}>
        {label}
        {tip !== undefined && (
          <span title={tip}>{' '}<IconInfoCircle size={12} aria-hidden="true" className="nm-wl-icon" /></span>
        )}
      </label>
      {children}
      {tip !== undefined && <VisuallyHidden id={`${id}-tip`}>{tip}</VisuallyHidden>}
    </div>
  )
}

function Candidate({ candidate, label, lines, onUse }: {
  candidate: LookupResult; label: string; lines: [string, string][]; onUse: () => void
}) {
  return (
    <div role="group" aria-label={label} className="nm-wl-candidate">
      <div className="nm-wl-candidate-head">
        <span className="nm-wl-badge">{label}</span>
        <strong>{candidate.name}</strong>
        {candidate.taxid !== null && <span className="nm-wl-muted">{WORDS.lookupTaxid(candidate.taxid)}</span>}
        <Button size="xs" variant="default" onClick={onUse}>{WORDS.useThis}</Button>
      </div>
      {lines.map(([name, value]) => (
        <span key={name} className="nm-wl-help nm-wl-line"><strong>{name}</strong>{value}</span>
      ))}
    </div>
  )
}

/** The lookup's end: its sentence and, when something was found, a card per database with Use This. */
function LookupAnswer({ data, onUse }: { data: WatchlistLookupResponse; onUse: (source: 'ncbi' | 'gtdb') => void }) {
  const ncbi = data.candidates.find((c) => c.source === 'ncbi')
  const gtdb = data.candidates.find((c) => c.source === 'gtdb')
  const record = data.lookup
  return (
    <div className="nm-wl-lookup">
      <NoticeBox level={data.state === 'done' ? 'info' : 'danger'} text={data.sentence} onDismiss={() => {}} closable={false} />
      {ncbi !== undefined && (
        <Candidate candidate={ncbi} label={WORDS.ncbi} onUse={() => onUse('ncbi')} lines={[
          [WORDS.lookupCommonName, record?.ncbi?.commonname || WORDS.notAvailable],
          [WORDS.lookupRank, ncbi.rank ?? WORDS.notAvailable],
        ]} />
      )}
      {gtdb !== undefined && (
        <Candidate candidate={gtdb} label={WORDS.gtdb} onUse={() => onUse('gtdb')} lines={[
          [WORDS.lookupTaxonomy, record?.gtdb?.gtdb_taxonomy || WORDS.notAvailable],
        ]} />
      )}
    </div>
  )
}

/**
 * Add Custom Species (Dash's accordion, closed when the page opens): the
 * name, NCBI taxid, database taxid, threat level, alert threshold, organism
 * type and annotation, in Dash's words and with its help. Lookup asks NCBI
 * and/or GTDB (the Databases choice) as a job and shows what each found;
 * Use This copies a result's name (and the NCBI taxid) into the form. Add
 * sends the form (POST /watchlist/custom) with the lookup chosen by Use This
 * while the name is still the one it filled in, so the species records the
 * lookup's links; the server checks the numbers and duplicates and states
 * any refusal. A species added empties the form, as Dash's does. The form
 * stays as typed while the section is closed.
 */
export function AddSpecies({ follow, databases, waiting }: AddSpeciesProps) {
  const client = useQueryClient()
  const heading = useId()
  const id = useId()
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState<AddForm>(EMPTY)
  const [used, setUsed] = useState<Used | null>(null)
  const [adding, setAdding] = useState(false)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)
  const lookup = useWatchlistLookup(follow.jobId, follow.ended)
  const set = (name: keyof AddForm, value: string) => setForm((prev) => ({ ...prev, [name]: value }))
  const f = (name: string) => `${id}-${name}`
  const named = form.name.trim() !== ''
  const lookingUp = follow.pending !== null || follow.running

  const startLookup = () => {
    follow.clear()
    setUsed(null)
    void follow.start(() => api.watchlistLookup(form.name.trim(), databases))
  }

  const use = (source: 'ncbi' | 'gtdb') => {
    const data = lookup.data
    const candidate = data?.candidates.find((c) => c.source === source)
    if (data === undefined || candidate === undefined) return
    const name = source === 'ncbi' ? data.lookup?.ncbi?.sciname || candidate.name : candidate.name
    const taxid = source === 'ncbi' && candidate.taxid !== null ? String(candidate.taxid) : ''
    setForm((prev) => ({ ...prev, name, taxid }))
    setUsed(data.lookup === null ? null : { name, record: data.lookup })
  }

  const add = async () => {
    setAdding(true)
    setNotice(null)
    try {
      const threshold = numberOrText(form.alert_threshold)
      const answer = await api.watchlistCustomAdd({
        name: form.name,
        taxid: numberOrText(form.taxid),
        db_taxid: numberOrText(form.db_taxid),
        threat_level: form.threat_level,
        alert_threshold: threshold ?? 10,
        organism_type: form.organism_type === '' ? null : form.organism_type,
        annotation: form.annotation,
        lookup: used !== null && used.name === form.name ? used.record : null,
      })
      void client.invalidateQueries({ queryKey: keys.watchlistAll })
      if (answer.status === 409) {
        const refusal = answer.body as WatchlistRefusal
        setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
        return
      }
      setNotice({ kind: 'changed', sentence: (answer.body as WatchlistChanged).sentence })
      setForm(EMPTY)
      setUsed(null)
      follow.clear()
    } catch (error) {
      setNotice(failureOf(error))
    } finally {
      setAdding(false)
    }
  }

  // The lookup's end: its candidates once its result is read, else why it could not be read.
  let outcome: { node: ReactNode; urgent: boolean } | undefined
  if (follow.ended) {
    if (lookup.data !== undefined) {
      outcome = { node: <LookupAnswer data={lookup.data} onUse={use} />, urgent: lookup.data.state !== 'done' }
    } else if (lookup.isError) {
      outcome = {
        node: <NoticeBox level="warning" text={errorText(lookup.error, OWN_WORDS.jobUnreadable)} onDismiss={follow.clear} />,
        urgent: true,
      }
    } else outcome = { node: null, urgent: false }
  }

  const Chevron = open ? IconChevronDown : IconChevronRight
  const tip = (name: string) => `${f(name)}-tip`
  return (
    <section className="nm-wl-card" aria-labelledby={heading}>
      <h2 className="nm-wl-card-title">
        <button type="button" id={heading} className="nm-wl-section-toggle" aria-expanded={open} aria-controls={id}
          onClick={() => setOpen(!open)}>
          <Chevron size={16} aria-hidden="true" />
          {WORDS.addTitle}
          <small className="nm-wl-muted">{WORDS.addSubtitle}</small>
        </button>
      </h2>
      <div id={id} hidden={!open} className="nm-wl-add">
        <p className="nm-wl-help">
          {WORDS.addIntroLead}<strong>{WORDS.lookup}</strong>{WORDS.addIntroMiddle}
          {WORDS.addIntroImport}<strong>{WORDS.importYaml}</strong>{WORDS.addIntroTail}
        </p>
        <fieldset className="nm-wl-fields nm-wl-add-fields" disabled={adding}>
          <Field id={f('name')} label={WORDS.speciesName}>
            <input id={f('name')} type="text" placeholder={WORDS.speciesPlaceholder} value={form.name}
              onChange={(e) => set('name', e.currentTarget.value)} />
          </Field>
          <Field id={f('taxid')} label={WORDS.taxonomyId} tip={WORDS.taxonomyIdTitle}>
            <input id={f('taxid')} type="text" inputMode="numeric" placeholder={WORDS.taxonomyIdPlaceholder} value={form.taxid}
              aria-describedby={tip('taxid')} onChange={(e) => set('taxid', e.currentTarget.value)} />
          </Field>
          <Field id={f('db_taxid')} label={WORDS.dbTaxidLabel} tip={WORDS.dbTaxidTitle}>
            <input id={f('db_taxid')} type="text" inputMode="numeric" placeholder={WORDS.optional} value={form.db_taxid}
              aria-describedby={tip('db_taxid')} onChange={(e) => set('db_taxid', e.currentTarget.value)} />
          </Field>
          <Field id={f('threat_level')} label={WORDS.threatLevel}>
            <select id={f('threat_level')} value={form.threat_level} onChange={(e) => set('threat_level', e.currentTarget.value)}>
              {THREAT_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <Field id={f('alert_threshold')} label={WORDS.threshold}>
            <input id={f('alert_threshold')} type="text" inputMode="numeric" value={form.alert_threshold}
              onChange={(e) => set('alert_threshold', e.currentTarget.value)} />
          </Field>
          <Field id={f('organism_type')} label={WORDS.organismType}>
            <select id={f('organism_type')} value={form.organism_type} onChange={(e) => set('organism_type', e.currentTarget.value)}>
              <option value="">{WORDS.unspecified}</option>
              {ORGANISM_TYPE_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </Field>
          <div className="nm-wl-field-wide">
            <Field id={f('annotation')} label={WORDS.annotation} tip={WORDS.addAnnotationTitle}>
              <input id={f('annotation')} type="text" placeholder={WORDS.annotationPlaceholder} value={form.annotation}
                aria-describedby={tip('annotation')} onChange={(e) => set('annotation', e.currentTarget.value)} />
            </Field>
          </div>
        </fieldset>
        <div className="nm-wl-actions">
          <Button size="xs" variant="default" disabled={!named || lookingUp} loading={follow.pending === 'start'}
            leftSection={<IconSearch size={14} aria-hidden="true" />} onClick={startLookup}>
            {WORDS.lookup}
          </Button>
          <Button size="xs" disabled={!named || adding || waiting} loading={adding}
            leftSection={<IconPlus size={14} aria-hidden="true" />} onClick={() => void add()}>
            {WORDS.add}
          </Button>
        </div>
        <JobRegions follow={follow} label={OWN_WORDS.lookupNotices} outcome={outcome} />
        <NoticeRegions notice={notice} label={OWN_WORDS.addNotices} onDismiss={() => setNotice(null)} />
      </div>
    </section>
  )
}
