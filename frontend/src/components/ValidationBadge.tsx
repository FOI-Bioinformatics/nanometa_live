import { VisuallyHidden } from '@mantine/core'
import { useId } from 'react'

import { validationStyle } from '../theme/tone'
import './ValidationBadge.css'

export interface ValidationBadgeProps {
  /** The level or status as the API sent it; it picks the colour and the icon. */
  status: string
  label: string
  detail: string
  /** The method ("BLAST", "minimap2"), shown before the label when the page names it. */
  method?: string
  /**
   * True: the detail is printed beside the badge (the Organisms page, as the
   * current interface prints it). False: it is the badge's title and a hidden
   * description (the Dashboard's alert card).
   */
  detailVisible?: boolean
}

/**
 * A validation badge: the words Python sent (label, detail, method), with the
 * colour and icon of the level. Confirmed levels are info, partial and
 * failed ones caution, none is green or red (see validationStyle).
 */
export function ValidationBadge({ status, label, detail, method, detailVisible = false }: ValidationBadgeProps) {
  const s = validationStyle(status)
  const detailId = useId()
  const badge = (
    <span
      className="nm-validation"
      data-validation={status}
      data-method={method}
      data-tone={s.tone}
      title={detailVisible ? undefined : detail}
      aria-describedby={detailVisible ? undefined : detailId}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={14} aria-hidden="true" />
      {method !== undefined ? `${method}: ${label}` : label}
    </span>
  )
  if (detailVisible) {
    return <span className="nm-validation-group">{badge}<span className="nm-validation-detail">{detail}</span></span>
  }
  return <>{badge}<VisuallyHidden id={detailId}>{detail}</VisuallyHidden></>
}
