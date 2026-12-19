import { IconChevronDown, IconChevronRight, IconInfoCircle } from '@tabler/icons-react'
import { useId, type ReactNode } from 'react'

import { configLevelStyle } from '../theme/tone'

export interface FieldGroupProps {
  title: string
  /** Python's sentence drawn with the group, or null. */
  note: string | null
  /** Python's tooltip of the group's heading, or null. */
  tooltip: string | null
  /** Drawn collapsed until opened (Python's `advanced`). */
  advanced: boolean
  open: boolean
  onToggle: () => void
  children: ReactNode
}

function GroupNote({ text }: { text: string }) {
  const style = configLevelStyle('info')
  return (
    <p className="nm-config-group-note" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={14} aria-hidden="true" className="nm-config-sentence-icon" />
      <span>{text}</span>
    </p>
  )
}

/**
 * One group of the form. A group Python marks advanced is a disclosure,
 * collapsed until opened, as in Dash's Advanced accordion; its fields are
 * not rendered while it is closed, so the page holds only what is shown.
 */
export function FieldGroup({ title, note, tooltip, advanced, open, onToggle, children }: FieldGroupProps) {
  const heading = useId()
  const panel = useId()
  const tip = useId()
  const body = (
    <div id={panel} className="nm-config-group-body">
      {note && <GroupNote text={note} />}
      {children}
    </div>
  )
  if (!advanced) {
    return (
      <section className="nm-config-group" aria-labelledby={heading}>
        <h2 id={heading} className="nm-config-group-title" aria-describedby={tooltip ? tip : undefined}>
          {title}
          {tooltip && (
            <span className="nm-config-tip" title={tooltip}><IconInfoCircle size={16} aria-hidden="true" /></span>
          )}
        </h2>
        {tooltip && <span id={tip} hidden>{tooltip}</span>}
        {body}
      </section>
    )
  }
  const Chevron = open ? IconChevronDown : IconChevronRight
  return (
    <section className="nm-config-group nm-config-advanced" aria-labelledby={heading}>
      <h2 className="nm-config-group-title">
        <button id={heading} type="button" className="nm-config-toggle" aria-expanded={open}
          aria-controls={open ? panel : undefined} onClick={onToggle}>
          <Chevron size={16} aria-hidden="true" />
          <span>{title}</span>
        </button>
      </h2>
      {open && body}
    </section>
  )
}
