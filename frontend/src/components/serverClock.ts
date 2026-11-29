import { useEffect, useState } from 'react'

import { useRunStatus, useSamples } from '../api/queries'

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
 * or the run status has answered. Both responses carry `server_time`; the
 * one with the newer server time is used, plus the time that has passed
 * here since that answer arrived, so a timestamp the server sent can be
 * aged without trusting this computer's clock (the two may differ when the
 * page is opened from another machine). Updated every second.
 */
export function useServerNow(): number | null {
  const samples = useSamples()
  const run = useRunStatus()
  const now = useNow()
  const answers = [
    samples.data === undefined ? null : { server: samples.data.server_time, at: samples.dataUpdatedAt },
    run.data === undefined ? null : { server: run.data.server_time, at: run.dataUpdatedAt },
  ].filter((a): a is { server: number; at: number } => a !== null && Number.isFinite(a.server))
  if (answers.length === 0) return null
  const newest = answers.reduce((a, b) => (b.server > a.server ? b : a))
  return newest.server + Math.max(0, (now - newest.at) / 1000)
}
