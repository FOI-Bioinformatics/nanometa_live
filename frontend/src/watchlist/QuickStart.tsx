import { Button } from '@mantine/core'
import { IconBolt } from '@tabler/icons-react'
import { useId } from 'react'

import type { WatchlistListView } from '../api/client'
import { WORDS } from './words'

export interface QuickStartProps {
  lists: WatchlistListView[]
  /** True while a write is answered: every button waits. */
  waiting: boolean
  /** Switch one list to the wanted state. */
  onSet: (list: WatchlistListView, enabled: boolean) => void
}

/**
 * The quick-start card: one button per built-in list, in the order the
 * server sends them (Dash's quick-start order), named and described as the
 * list's file names and describes it. A list that is on is drawn with a solid
 * background and announced as pressed; a press asks for the other state.
 * The operator's own lists are not quick-start lists.
 */
export function QuickStart({ lists, waiting, onSet }: QuickStartProps) {
  const heading = useId()
  const builtin = lists.filter((l) => l.kind === 'builtin')
  return (
    <section className="nm-wl-card nm-wl-quick" aria-labelledby={heading}>
      <h2 id={heading} className="nm-wl-card-title">
        <IconBolt size={16} aria-hidden="true" />
        {WORDS.quickStartTitle}
      </h2>
      <p className="nm-wl-help">{WORDS.quickStartHelp}</p>
      <div className="nm-wl-quick-grid">
        {builtin.map((list) => (
          <div key={list.list_id} className="nm-wl-quick-item">
            <Button
              fullWidth
              size="sm"
              variant={list.enabled ? 'filled' : 'default'}
              aria-pressed={list.enabled}
              title={list.description}
              disabled={waiting}
              onClick={() => onSet(list, !list.enabled)}
            >
              {list.name}
            </Button>
            <span className="nm-wl-help nm-wl-quick-desc">{list.description}</span>
          </div>
        ))}
      </div>
    </section>
  )
}
