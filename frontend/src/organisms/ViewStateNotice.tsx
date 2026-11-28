import { IconCircleDashed, IconHourglass } from '@tabler/icons-react'

import type { components } from '../api/schema'
import { toneStyle } from '../theme/tone'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']

/**
 * A view that holds no rows, in its own words: the title and the message as
 * the API sent them, with an icon and a tone that follow what the state means
 * (not measured and a failed read are cautions, a sample without output or
 * results is neutral). It is never drawn as counts of zero or as an empty
 * list.
 */
export function ViewStateNotice({ view }: { view: Pick<View, 'state' | 'title' | 'message'> }) {
  const caution = view.state === 'error' || view.state === 'not_measured'
  const s = toneStyle(caution ? 'caution' : 'neutral')
  const Icon = view.state === 'not_measured' ? IconHourglass : view.state === 'error' ? s.Icon : IconCircleDashed
  return (
    <p
      className="nm-org-notice"
      data-tone={caution ? 'caution' : 'neutral'}
      data-view-state={view.state}
      role={view.state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span><strong>{view.title}</strong> {view.message}</span>
    </p>
  )
}
