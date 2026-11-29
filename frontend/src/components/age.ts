// How old a timestamp is, as the page words it. One definition in Python
// (_format_age_label and _band_for_age in app/components/freshness_pill.py),
// reproduced here and tested against tests/fixtures/api/rules.age_label.json.

export type AgeBand = 'fresh' | 'ageing' | 'old' | 'unknown'

const FRESH_BELOW_S = 60
const AGEING_BELOW_S = 300
const HOUR_S = 3600

function known(ageSeconds: number | null): ageSeconds is number {
  return ageSeconds !== null && Number.isFinite(ageSeconds) && ageSeconds >= 0
}

/** '12s', '3m', '1h+', or '--' when the age is unknown or negative. Truncates, never rounds. */
export function ageLabel(ageSeconds: number | null): string {
  if (!known(ageSeconds)) return '--'
  if (ageSeconds < FRESH_BELOW_S) return `${Math.floor(ageSeconds)}s`
  if (ageSeconds < HOUR_S) return `${Math.floor(ageSeconds / 60)}m`
  return '1h+'
}

export function ageBand(ageSeconds: number | null): AgeBand {
  if (!known(ageSeconds)) return 'unknown'
  if (ageSeconds < FRESH_BELOW_S) return 'fresh'
  if (ageSeconds < AGEING_BELOW_S) return 'ageing'
  return 'old'
}
