import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

import { useRunStatus, useSamples } from '../api/queries'

/**
 * A fixed "now" (milliseconds since the epoch) for everything below it, or
 * null for the computer's clock. Set only by the catalogue, so that an
 * example's ages and durations are those of its fixture, not of the day the
 * catalogue is opened.
 */
export const FixedNow = createContext<number | null>(null)

/** Date.now(), updated every second; the fixed time where FixedNow sets one. */
export function useNow(): number {
  const fixed = useContext(FixedNow)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (fixed !== null) return undefined
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [fixed])
  return fixed ?? now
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

/**
 * Draws `children` with the server's clock (useServerNow), every second.
 * Only what the function returns is drawn again on a tick, so it belongs
 * around the text that states an age or a duration, never around a page: a
 * page that called the hook itself drew its 96-row table every second.
 */
export function ServerNow({ children }: { children: (serverNow: number | null) => ReactNode }): ReactNode {
  return children(useServerNow())
}
