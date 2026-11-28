import { VisuallyHidden } from '@mantine/core'

import { useOrganisms } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { useSelectedSample } from '../shell/useSelectedSample'

/**
 * The Organisms page, as a frame: the sample comes from the root search
 * parameter, the answer from useOrganisms, and the view's sample and state are
 * shown as they arrive. The components of the page follow in later tasks.
 */
export function OrganismsPage() {
  const [sample] = useSelectedSample()
  const query = useOrganisms(sample ?? undefined)
  return (
    <div>
      <VisuallyHidden><h1>Organisms</h1></VisuallyHidden>
      <QueryFrame query={query} errorText="The organisms could not be loaded.">
        {(data) => <p data-testid="organisms-frame">{data.view.sample} {data.view.state}</p>}
      </QueryFrame>
    </div>
  )
}
