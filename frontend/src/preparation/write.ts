import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'

import type { PrepWriteAnswer } from '../api/client'
import { keys } from '../api/queries'
import { failureOf, noticeOf, type PreparationNotice } from './outcome'

/**
 * One section's writes that change something within the request (Check
 * Everything, the profile override, a genome delete): which one is in flight
 * (its key; the section's controls wait while one is), and the notice of the
 * last answer, which the section draws beside its controls. After any answer
 * the queries under `refresh` (the page by default) are read again, so what
 * the page shows is what the server holds. Nothing is changed in the page
 * before the server answers.
 */
export function usePreparationWrite() {
  const client = useQueryClient()
  const [pending, setPending] = useState<string | null>(null)
  const [notice, setNotice] = useState<PreparationNotice | null>(null)

  const send = useCallback(async (key: string, write: () => Promise<PrepWriteAnswer>,
    refresh: readonly (readonly unknown[])[] = [keys.preparationAll]) => {
    setPending(key)
    setNotice(null)
    try {
      const answer = await write()
      setNotice(noticeOf(answer))
      await Promise.all(refresh.map((queryKey) => client.invalidateQueries({ queryKey })))
      return answer
    } catch (error) {
      setNotice(failureOf(error))
      return null
    } finally {
      setPending(null)
    }
  }, [client])

  return { pending, notice, send, dismiss: () => setNotice(null) }
}

export type PreparationWrite = ReturnType<typeof usePreparationWrite>
