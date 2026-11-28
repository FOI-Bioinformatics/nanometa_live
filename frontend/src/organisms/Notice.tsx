import type { Icon } from '@tabler/icons-react'

import { toneStyle } from '../theme/tone'
import './organisms.css'

/**
 * A title and a message in a box with an icon, in a neutral or caution tone.
 * The caller says what the words are and which tone fits; the component
 * decides nothing about states.
 */
export function Notice({ title, message, tone, icon, viewState, alert = false }: {
  title: string
  message: string
  tone: 'neutral' | 'caution'
  icon?: Icon
  viewState?: string
  alert?: boolean
}) {
  const s = toneStyle(tone)
  const Glyph = icon ?? s.Icon
  return (
    <p
      className="nm-org-notice"
      data-tone={tone}
      data-view-state={viewState}
      role={alert ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <Glyph size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span><strong>{title}</strong> {message}</span>
    </p>
  )
}
