import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleDashed,
  IconCircleMinus,
  IconEye,
  IconHelpCircle,
  IconHourglass,
  IconInfoCircle,
  IconShieldCheck,
  IconShieldExclamation,
  IconShieldOff,
  IconShieldQuestion,
  IconShieldX,
  type Icon,
} from '@tabler/icons-react'

import type { components } from '../api/schema'

export type Tone = components['schemas']['VerdictView']['tone']
type HeaderColor = components['schemas']['HeaderStatusView']['color']

// The colours are CSS variables defined from tokens.ts for the active theme
// (see theme/theme.ts), so one call serves light and dark.
const v = (tone: Tone, part: 'bg' | 'border' | 'fg') => `var(--nm-tone-${tone}-${part})`

const ICONS: Record<Tone, Icon> = {
  danger: IconAlertOctagon,
  caution: IconAlertTriangle,
  ok: IconCircleCheck,
  info: IconInfoCircle,
  neutral: IconCircleDashed,
}

// A short generic word beside the icon. It names the tone, never the run or
// the verdict, which carries its own title elsewhere.
const WORDS: Record<Tone, string> = {
  danger: 'Action',
  caution: 'Caution',
  ok: 'Clear',
  info: 'Info',
  neutral: 'Inactive',
}

export function toneStyle(tone: Tone): { bg: string; border: string; fg: string; Icon: Icon; word: string } {
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon: ICONS[tone], word: WORDS[tone] }
}

// A foreground colour for the run-status dot and the text beside it. These
// have their own tokens because a tone border is a boundary colour (3:1), not
// a text colour (4.5:1).
export function headerColor(c: HeaderColor): string {
  return `var(--nm-header-${c})`
}

type RunColor = components['schemas']['RunStateView']['color']

// The run-state badge borrows the tone tokens. Red and green stay reserved
// (a detection, an earned ALL CLEAR), so a run that is going is info, a stop
// or a failure is a caution, and an idle or finished run is neutral; the
// word beside the colour, run.run_state as sent, tells them apart.
const RUN_TONES: Record<RunColor, Exclude<Tone, 'danger' | 'ok'>> = {
  success: 'info',
  danger: 'caution',
  warning: 'caution',
  info: 'neutral',
  secondary: 'neutral',
}

export function runColor(c: RunColor): { bg: string; border: string; fg: string } {
  const tone = RUN_TONES[c]
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg') }
}

type ReadinessLevel = components['schemas']['ReadinessBadgeView']['level']

// The readiness badge's colour and icon, from the level Python sends
// (badge.level). Ready is info, not green: green is reserved for an earned
// ALL CLEAR. Blocking and warning are cautions; the other three neutral.
const READINESS: Record<ReadinessLevel, { tone: Exclude<Tone, 'danger' | 'ok'>; Icon: Icon }> = {
  ready: { tone: 'info', Icon: IconCircleCheck },
  blocking: { tone: 'caution', Icon: IconAlertTriangle },
  warning: { tone: 'caution', Icon: IconAlertTriangle },
  unknown: { tone: 'neutral', Icon: IconHelpCircle },
  unconfigured: { tone: 'neutral', Icon: IconCircleDashed },
  checking: { tone: 'neutral', Icon: IconHourglass },
}

export function readinessStyle(level: ReadinessLevel): { bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = READINESS[level]
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type ValidationTone = Exclude<Tone, 'danger' | 'ok'>

// The validation badge's colour and icon, from the summary's status as sent
// (its words come from Python: validation.label). A confirmed validation is
// info, not green, and a result that did not confirm is a caution, not red:
// both colours are reserved. Statuses mirror the Dash badge's appearance
// table (_VALIDATION_BADGE_STYLES, app/components/pathogen_alert.py); one
// this table does not know is neutral, with a question icon.
const VALIDATION: Record<string, { tone: ValidationTone; Icon: Icon }> = {
  confirmed: { tone: 'info', Icon: IconShieldCheck },
  validated: { tone: 'info', Icon: IconShieldCheck },
  partial: { tone: 'caution', Icon: IconShieldExclamation },
  uncertain: { tone: 'caution', Icon: IconShieldExclamation },
  low: { tone: 'caution', Icon: IconShieldX },
  failed: { tone: 'caution', Icon: IconShieldOff },
  pending: { tone: 'neutral', Icon: IconHourglass },
  // The Organisms page's badge levels (ValidationBadgeView.level): the page
  // words them, the colour is the same as the status of the same meaning.
  no_data: { tone: 'neutral', Icon: IconShieldQuestion },
}

export function validationStyle(status: string): { tone: ValidationTone; bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = VALIDATION[status] ?? { tone: 'neutral', Icon: IconShieldQuestion }
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}

type AlertTier = components['schemas']['AlertCardView']['tier']

// An alert card's colour family and icon, from the tier Python sends. Red is
// for watched organisms above threshold, so critical and high cards are the
// danger family; a watched-tier card is a caution. The tier word beside the
// icon tells critical from high (see dashboard/words.ts); a critical card is
// also filled with its tone, the others sit on the surface with a tone edge.
const TIERS: Record<AlertTier, { tone: 'danger' | 'caution'; Icon: Icon; filled: boolean }> = {
  critical: { tone: 'danger', Icon: IconAlertOctagon, filled: true },
  high: { tone: 'danger', Icon: IconAlertTriangle, filled: false },
  watched: { tone: 'caution', Icon: IconEye, filled: false },
}

export function alertTierStyle(tier: AlertTier):
  { tone: 'danger' | 'caution'; bg: string; border: string; fg: string; Icon: Icon; filled: boolean } {
  const { tone, Icon, filled } = TIERS[tier]
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon, filled }
}

type ReadSupport = components['schemas']['OrganismRowView']['read_support']

// A read-support level's colour and icon. The level counts reads only and
// does not confirm an identification, so none of the four is green or red:
// high and moderate and none are neutral, low is a caution; the word beside
// the icon (read_support_labels, as sent) and the icon tell them apart.
const READ_SUPPORT: Record<ReadSupport, { tone: 'neutral' | 'caution'; Icon: Icon }> = {
  high: { tone: 'neutral', Icon: IconCircleCheck },
  moderate: { tone: 'neutral', Icon: IconCircleMinus },
  low: { tone: 'caution', Icon: IconAlertTriangle },
  none: { tone: 'neutral', Icon: IconCircleDashed },
}

export function readSupportStyle(level: ReadSupport):
  { tone: 'neutral' | 'caution'; bg: string; border: string; fg: string; Icon: Icon } {
  const { tone, Icon } = READ_SUPPORT[level]
  return { tone, bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon }
}
