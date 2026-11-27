import { Text } from '@mantine/core'

import { useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'

/**
 * header.details, complete. It sits on its own full-width line under the
 * verdict strip, where it may wrap to any length without moving the top
 * bar's controls or the strip.
 */
export function HeaderStatus() {
  const query = useRunStatus()
  return (
    <div className="nm-details">
      {/* No stale mark here: the connection notice states the loss and its
          time, and the run state above carries its own mark. */}
      <QueryFrame query={query} marksStale errorText="The run status could not be loaded" staleText="">
        {({ header }) => <Text size="sm" className="nm-wrap">{header.details}</Text>}
      </QueryFrame>
    </div>
  )
}
