import { Button, VisuallyHidden } from '@mantine/core'
import { memo, useId, useState, type ReactNode } from 'react'

import type { SamplesResponse } from '../api/client'
import { toneStyle } from '../theme/tone'
import { ageBand, ageLabel, type AgeBand } from '../components/age'
import { useNow } from '../components/serverClock'
import { OWN_WORDS, WORDS } from './words'
import './organisms.css'

type Sample = SamplesResponse['samples'][number]

// No green: a fresh sample is plain, an ageing or old one is a caution (its
// word and the band tell them apart), an unknown age is plain and muted.
const BAND_WORD: Record<AgeBand, string> = {
  fresh: OWN_WORDS.bandFresh,
  ageing: OWN_WORDS.bandAgeing,
  old: OWN_WORDS.bandOld,
  unknown: OWN_WORDS.bandUnknown,
}

const BAND_TONE: Record<AgeBand, 'neutral' | 'caution'> = {
  fresh: 'neutral',
  ageing: 'caution',
  old: 'caution',
  unknown: 'neutral',
}

/** The most samples whose pills are shown at once; more are counted by band, the pills behind a button. */
export const FRESHNESS_PILLS = 12

const BANDS: readonly AgeBand[] = ['fresh', 'ageing', 'old', 'unknown']

/** One sample's pill; drawn again only when its label or band changes. */
const FreshnessPill = memo(function FreshnessPill({ name, label, band }: { name: string; label: string; band: AgeBand }) {
  const tone = toneStyle(BAND_TONE[band])
  return (
    <span className="nm-org-fresh-sample">
      <span className="nm-org-fresh-name">{name}</span>
      <span
        className="nm-org-badge"
        data-band={band}
        data-tone={BAND_TONE[band]}
        aria-hidden="true"
        style={{ background: tone.bg, color: band === 'unknown' ? 'var(--nm-text-muted)' : tone.fg, borderColor: tone.border }}
      >
        {band === 'ageing' || band === 'old' ? <tone.Icon size={14} aria-hidden="true" /> : null}
        {label}
      </span>
      <VisuallyHidden>{`${WORDS.sinceLastData(name, label)}, ${BAND_WORD[band]}`}</VisuallyHidden>
    </span>
  )
})

interface Ages { samples: Sample[]; serverTime: number; receivedAt: number }

/**
 * What follows the clock: the counts by age (with `toggle`, the button of
 * the row, which a tick does not draw again) and the pills. One clock for
 * both, so that they never disagree.
 */
function FreshnessAges({ samples, serverTime, receivedAt, id, toggle, showPills }:
  Ages & { id: string; toggle: ReactNode | null; showPills: boolean }) {
  const now = useNow()
  const elapsed = Math.max(0, (now - receivedAt) / 1000)
  const ages = samples.map((s) =>
    (s.last_data_at === null || s.last_data_at === undefined ? null : serverTime - s.last_data_at + elapsed))
  const bands = ages.map(ageBand)
  const parts = BANDS.map((b) => [bands.filter((x) => x === b).length, BAND_WORD[b]] as const)
    .filter(([n]) => n > 0).map(([n, w]) => `${n} ${w}`)
  return (
    <>
      {toggle === null ? null : (
        <p className="nm-org-fresh-summary">
          {OWN_WORDS.freshnessSummary(parts)}
          {toggle}
        </p>
      )}
      {showPills ? (
        <div id={id} role="group" aria-label={OWN_WORDS.freshnessGroup} className="nm-org-freshness">
          {samples.map((s, i) => <FreshnessPill key={s.name} name={s.display_name} label={ageLabel(ages[i])} band={bands[i]} />)}
        </div>
      ) : null}
    </>
  )
}

/**
 * How long ago each sample last had data, for two or more samples. The age is
 * the server's (`server_time - last_data_at`, both from one response) plus the
 * time that has passed here since the response arrived, recomputed every
 * second with no request. Label and band follow the shared rule (components/age.ts).
 * Each entry also carries Dash's per-sample sentence and the band's word as
 * text for assistive technology: the short label alone says neither what it
 * counts nor whether it is old.
 */
export function FreshnessRow({ samples, serverTime, receivedAt }: Ages) {
  const [open, setOpen] = useState(false)
  const id = useId()
  if (samples.length < 2) return null
  const many = samples.length > FRESHNESS_PILLS
  const toggle = many ? (
    <Button size="compact-xs" variant="default" aria-expanded={open} aria-controls={open ? id : undefined}
      onClick={() => setOpen((o) => !o)}>
      {open ? OWN_WORDS.freshnessHide : OWN_WORDS.freshnessShow(samples.length)}
    </Button>
  ) : null
  return (
    <FreshnessAges samples={samples} serverTime={serverTime} receivedAt={receivedAt} id={id} toggle={toggle}
      showPills={!many || open} />
  )
}
