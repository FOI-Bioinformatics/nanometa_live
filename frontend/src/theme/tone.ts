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
