// The Taxonomy page and each of its parts as catalogue entries: each part
// reads the page's own query (All Samples, no settings in the URL) and is
// handed what the page hands it. The page is drawn without its visually
// hidden h1 (the catalogue's own page owns the one h1). A settings change in
// an entry writes the entry's own URL and asks for a chart the catalogue does
// not send: the request fails at once, as every catalogue request does.

import { useState, type ReactNode } from 'react'

import type { TaxonomyResponse } from '../api/client'
import { useTaxonomy } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { TaxonomyControls } from '../taxonomy/TaxonomyControls'
import { TaxonomyHelp } from '../taxonomy/TaxonomyHelp'
import { TaxonomyPageBody } from '../taxonomy/TaxonomyPage'
import { OWN_WORDS } from '../taxonomy/words'

type View = TaxonomyResponse['view']

const page = (node: ReactNode) => <div className="nm-tax-page">{node}</div>

/** The page's sections in the page's frame. */
export function TaxonomyPagePart() {
  // The Export link of an example names no file of the current run.
  return page(<TaxonomyPageBody exportHref={() => 'about:blank'} />)
}

/** One part of the page, in the states of the page's own query. */
export function TaxonomyPart({ draw }: { draw: (view: View) => ReactNode }) {
  const query = useTaxonomy(undefined, '')
  return page(
    <QueryFrame query={query} errorText={OWN_WORDS.taxonomyError}>
      {(d) => draw(d.view)}
    </QueryFrame>,
  )
}

/** The controls of a view; the Advanced Settings open when `open` is set. Changes send nothing. */
export function ControlsPart({ view, open = false }: { view: View; open?: boolean }) {
  const [advancedOpen, setAdvancedOpen] = useState(open)
  return (
    <TaxonomyControls
      settings={view.settings}
      presets={view.presets}
      hint={view.min_reads_hint}
      onChange={() => {}}
      updating={false}
      advancedOpen={advancedOpen}
      onAdvancedToggle={() => setAdvancedOpen((o) => !o)}
    />
  )
}

/** The help section for a view, in the page's frame. */
export function HelpPart({ view }: { view: View['settings']['view'] }) {
  return page(<TaxonomyHelp view={view} />)
}
