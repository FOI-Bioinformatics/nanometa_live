import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'

import type { WatchlistWriteAnswer } from '../api/client'
import { keys } from '../api/queries'
import { failureOf, noticeOf, type WatchlistNotice } from './outcome'

/**
 * The page's writes: which one is in flight (its key; every write control
 * waits while one is), and the notice of the last answer. A change sends the
 * wanted state; after any answer the page is read again, so what it shows is
 * the watchlist as the server holds it (a refusal may say that the page was
 * behind). Nothing is changed in the page before the server answers.
 */
export function useWatchlistWrite() {
  const client = useQueryClient()
  const [pending, setPending] = useState<string | null>(null)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)

  const send = useCallback(async (key: string, write: () => Promise<WatchlistWriteAnswer>) => {
    setPending(key)
    setNotice(null)
    try {
      const answer = await write()
      setNotice(noticeOf(answer))
      await client.invalidateQueries({ queryKey: keys.watchlistAll })
      return answer
    } catch (error) {
      setNotice(failureOf(error))
      return null
    } finally {
      setPending(null)
    }
  }, [client])

  return { pending, notice, send, announce: setNotice, dismiss: () => setNotice(null) }
}
