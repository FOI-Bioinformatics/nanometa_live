import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import { useId, type ReactNode } from 'react'

/**
 * One of the current interface's closed "Advanced" sections: a heading that
 * holds the button, and a region named by it whose content (and any request
 * it makes) exists only while it is open. The introduction is the section's
 * first line, as in the current interface.
 */
export function Advanced({ title, intro, open, onToggle, children }: {
  title: string
  intro: string
  open: boolean
  onToggle: () => void
  children: () => ReactNode
}) {
  const buttonId = useId()
  const panelId = useId()
  const Chevron = open ? IconChevronDown : IconChevronRight
  return (
    <section className="nm-val-advanced">
      <h3 className="nm-val-advanced-heading">
        <button type="button" id={buttonId} aria-expanded={open} aria-controls={open ? panelId : undefined} onClick={onToggle}>
          <Chevron size={16} aria-hidden="true" />
          <span>{title}</span>
        </button>
      </h3>
      {open ? (
        <div id={panelId} role="region" aria-labelledby={buttonId} className="nm-val-advanced-body">
          <p className="nm-val-muted">{intro}</p>
          {children()}
        </div>
      ) : null}
    </section>
  )
}
