import { IconChevronDown, IconChevronRight } from '@tabler/icons-react'
import { useId, type ReactNode } from 'react'

/**
 * A closed section whose content exists in the document only while it is
 * open (the current interface's collapsed accordion items): a heading that
 * holds the button, and a region named by the button.
 */
export function Disclosure({ title, level, open, onToggle, children }: {
  title: string
  level: 2 | 3
  open: boolean
  onToggle: () => void
  children: () => ReactNode
}) {
  const buttonId = useId()
  const panelId = useId()
  const Chevron = open ? IconChevronDown : IconChevronRight
  const Heading = level === 2 ? 'h2' : 'h3'
  return (
    <section className="nm-tax-disclosure">
      <Heading className="nm-tax-disclosure-heading">
        <button
          type="button"
          id={buttonId}
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          onClick={onToggle}
        >
          <Chevron size={16} aria-hidden="true" />
          <span>{title}</span>
        </button>
      </Heading>
      {open ? (
        <div id={panelId} role="region" aria-labelledby={buttonId} className="nm-tax-disclosure-body">
          {children()}
        </div>
      ) : null}
    </section>
  )
}
