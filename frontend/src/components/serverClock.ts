import { useEffect, useState } from 'react'

import { useSamples } from '../api/queries'

/** Date.now(), updated every second. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

/**
 * The server's clock now, in epoch seconds, or null before the sample list
 * has answered. It is the sample list's `server_time` plus the time that has
 * passed here since that answer arrived, so a timestamp the server sent can
 * be aged without trusting this computer's clock (the two may differ when
 * the page is opened from another machine). Updated every second.
 */
export function useServerNow(): number | null {
  const query = useSamples()
  const now = useNow()
  if (query.data === undefined) return null
  return query.data.server_time + Math.max(0, (now - query.dataUpdatedAt) / 1000)
}
