import { VisuallyHidden } from '@mantine/core'
import { useEffect, useState } from 'react'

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
  if (samples.length < 2) return null
  const elapsed = Math.max(0, (now - receivedAt) / 1000)
  return (
    <div role="group" aria-label={OWN_WORDS.freshnessGroup} className="nm-org-freshness">
      {samples.map((s) => {
        const age = s.last_data_at === null || s.last_data_at === undefined ? null : serverTime - s.last_data_at + elapsed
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
}
