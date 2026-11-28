import { IconCircleDashed, IconHourglass } from '@tabler/icons-react'

import type { components } from '../api/schema'
import { Notice } from './Notice'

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
  return (
    <Notice
      title={view.title}
      message={view.message}
      tone={caution ? 'caution' : 'neutral'}
      icon={view.state === 'not_measured' ? IconHourglass : view.state === 'error' ? undefined : IconCircleDashed}
      viewState={view.state}
      alert={view.state === 'error'}
    />
  )
}
