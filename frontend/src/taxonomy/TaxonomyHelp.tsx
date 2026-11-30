import { useState } from 'react'

import type { TaxonomyResponse } from '../api/client'
import { Disclosure } from './Disclosure'
import { WORDS } from './words'

type ViewKind = TaxonomyResponse['view']['settings']['view']

const GUIDES: Record<ViewKind, { heading: string; items: readonly (readonly [string, string])[]; best: string }> = {
  sankey: {
    heading: WORDS.helpSankey,
    items: [
      [WORDS.helpLeftLabel, WORDS.helpLeft],
      [WORDS.helpRightLabel, WORDS.helpRight],
      [WORDS.helpFlowLabel, WORDS.helpFlow],
      [WORDS.helpPathsLabel, WORDS.helpPaths],
    ],
    best: WORDS.helpSankeyBest,
  },
  sunburst: {
    heading: WORDS.helpSunburst,
    items: [
      [WORDS.helpCenterLabel, WORDS.helpCenter],
      [WORDS.helpRingsLabel, WORDS.helpRings],
      [WORDS.helpSliceLabel, WORDS.helpSlice],
      [WORDS.helpClickLabel, WORDS.helpClick],
    ],
    best: WORDS.helpSunburstBest,
  },
}

// The current interface's third tip, to use the Export button, is left out:
// the Export button is not on this page before Phase 4.
const TIPS = [WORDS.helpTipMinimum, WORDS.helpTipViews] as const

/**
 * How to read the chart of the view drawn (the applied `view`), in the words
 * of the current interface, closed at first; its content is in the document
 * only while it is open.
 */
export function TaxonomyHelp({ view }: { view: ViewKind }) {
  const [open, setOpen] = useState(false)
  const guide = GUIDES[view]
  return (
    <Disclosure title={WORDS.helpTitle} level={2} open={open} onToggle={() => setOpen((o) => !o)}>
      {() => (
        <div className="nm-tax-help">
          <div>
            <h3>{guide.heading}</h3>
            <ul>
              {guide.items.map(([label, text]) => <li key={label}><strong>{label}</strong> <span>{text}</span></li>)}
            </ul>
            <p className="nm-tax-muted">{guide.best}</p>
          </div>
          <div>
            <h3>{WORDS.helpTips}</h3>
            <ul>
              {TIPS.map((tip) => <li key={tip}>{tip}</li>)}
            </ul>
          </div>
        </div>
      )}
    </Disclosure>
  )
}
