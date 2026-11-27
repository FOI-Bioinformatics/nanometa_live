import { Text } from '@mantine/core'

import { useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { NOT_CURRENT } from './texts'

/**
 * header.details, complete. It sits on its own full-width line under the
 * verdict strip, where it may wrap to any length without moving the top
 * bar's controls or the strip.
 */
export function HeaderStatus() {
  const query = useRunStatus()
  return (
    <div className="nm-details">
      <QueryFrame query={query} errorText="The run status could not be loaded" staleText={NOT_CURRENT}>
        {({ header }) => <Text size="sm" className="nm-wrap">{header.details}</Text>}
      </QueryFrame>
    </div>
  )
}
