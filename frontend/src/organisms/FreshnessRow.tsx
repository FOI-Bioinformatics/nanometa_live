import { Button, VisuallyHidden } from '@mantine/core'
import { useEffect, useId, useState } from 'react'

import type { SamplesResponse } from '../api/client'
import { toneStyle } from '../theme/tone'
import { ageBand, ageLabel, type AgeBand } from '../components/age'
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

function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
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
export function FreshnessRow({ samples, serverTime, receivedAt }:
  { samples: Sample[]; serverTime: number; receivedAt: number }) {
  const now = useNow()
  const [open, setOpen] = useState(false)
  const id = useId()
  if (samples.length < 2) return null
  const elapsed = Math.max(0, (now - receivedAt) / 1000)
  const ageOf = (s: Sample) =>
    (s.last_data_at === null || s.last_data_at === undefined ? null : serverTime - s.last_data_at + elapsed)
  const many = samples.length > FRESHNESS_PILLS
  const pills = (
    <div id={id} role="group" aria-label={OWN_WORDS.freshnessGroup} className="nm-org-freshness">
      {samples.map((s) => {
        const age = ageOf(s)
        const label = ageLabel(age)
        const band = ageBand(age)
        const tone = toneStyle(BAND_TONE[band])
        return (
          <span key={s.name} className="nm-org-fresh-sample">
            <span className="nm-org-fresh-name">{s.display_name}</span>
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
            <VisuallyHidden>{`${WORDS.sinceLastData(s.display_name, label)}, ${BAND_WORD[band]}`}</VisuallyHidden>
          </span>
        )
      })}
    </div>
  )
  if (!many) return pills
  const count = (band: AgeBand) => samples.filter((s) => ageBand(ageOf(s)) === band).length
  const parts = BANDS.map((b) => [count(b), BAND_WORD[b]] as const).filter(([n]) => n > 0).map(([n, w]) => `${n} ${w}`)
  return (
    <>
      <p className="nm-org-fresh-summary">
        {OWN_WORDS.freshnessSummary(parts)}
        <Button size="compact-xs" variant="default" aria-expanded={open} aria-controls={open ? id : undefined}
          onClick={() => setOpen((o) => !o)}>
          {open ? OWN_WORDS.freshnessHide : OWN_WORDS.freshnessShow(samples.length)}
        </Button>
      </p>
      {open ? pills : null}
    </>
  )
}
