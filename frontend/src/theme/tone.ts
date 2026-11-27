import {
  IconAlertOctagon,
  IconAlertTriangle,
  IconCircleCheck,
  IconCircleDashed,
  IconInfoCircle,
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

// A short generic word beside the icon. The verdict's own title is rendered
// elsewhere, so these words only name the kind of state.
const WORDS: Record<Tone, string> = {
  danger: 'Action',
  caution: 'Caution',
  ok: 'Clear',
  info: 'In progress',
  neutral: 'Idle',
}

export function toneStyle(tone: Tone): { bg: string; border: string; fg: string; Icon: Icon; word: string } {
  return { bg: v(tone, 'bg'), border: v(tone, 'border'), fg: v(tone, 'fg'), Icon: ICONS[tone], word: WORDS[tone] }
}

const HEADER_TONE: Record<HeaderColor, Tone> = {
  green: 'ok',
  red: 'danger',
  blue: 'info',
  orange: 'caution',
  gray: 'neutral',
}

export function headerColor(c: HeaderColor): string {
  return v(HEADER_TONE[c], 'border')
}
