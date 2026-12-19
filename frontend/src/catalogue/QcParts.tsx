// The Quality Control page and each of its parts as catalogue entries: each
// part reads the page's own query (All Samples) and is handed what the page
// hands it. The page is drawn without its visually hidden h1 (the
// catalogue's own page owns the one h1), and its export link leads to a
// blank page: an example must not download the current run's numbers.

import type { ReactNode } from 'react'

import type { QcResponse } from '../api/client'
import { useQc } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { useServerNow } from '../components/serverClock'
import { QcExport, QcPageBody } from '../qc/QcPage'
import { OWN_WORDS } from '../qc/words'

type View = QcResponse['view']

/** Where the catalogue's export links lead. */
export const BLANK = () => 'about:blank'

/** The page's sections in the page's frame. */
export function QcPagePart() {
  // Example data is never saved as PNG files named like a run's (no Export Plots).
  return <div className="nm-qc-page"><QcPageBody exportHref={BLANK} exportPlots={false} /></div>
}

/** One part of the page, in the states of the page's own query. */
export function QcPart({ draw }: { draw: (view: View, serverNow: number | null) => ReactNode }) {
  const query = useQc(undefined)
  const serverNow = useServerNow()
  return (
    <div className="nm-qc-page">
      <QueryFrame query={query} errorText={OWN_WORDS.qcError}>
        {(d) => draw(d.view, serverNow)}
      </QueryFrame>
    </div>
  )
}

/**
 * The export link, as the page draws it: beside the view's frame, not in it,
 * so it is drawn in every state of the query and is disabled only while the
 * view shown is not current.
 */
export function QcExportPart() {
  return <div className="nm-qc-page"><QcExport sample={null} hrefOf={BLANK} /></div>
}
