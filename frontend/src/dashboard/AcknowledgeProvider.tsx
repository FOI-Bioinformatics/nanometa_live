import { notifyManager, useQueryClient } from '@tanstack/react-query'
import { useSearch } from '@tanstack/react-router'
import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'

import { api, ApiError, WRITE_TIMEOUT_MS, type AcknowledgeRequest, type AckChanged, type AckRefusal } from '../api/client'
import { keys } from '../api/queries'
import { parseOpening } from '../report/opening'
import { AcknowledgeContext, type AckNotice } from './acknowledge'

/** What an acknowledgement changes, as the event alerts.acknowledged (api/events.ts). */
const CHANGED = [keys.alerts, keys.verdict, keys.reportAll]

/**
 * The acknowledgement in flight and its last answer, for the whole page.
 * Nothing is assumed of an answer: the cards, the line under the verdict and
 * an open report are read again and state what the server then holds, and the
 * buttons wait until they are in. One request at a time.
 *
 * A notice belongs to the place it was given in (the page, or an open
 * Pathogen Report) and goes when the report is opened or closed, so that it
 * is not announced a second time in the other place. An answer that comes
 * after the report was closed is given on the page.
 */
export function AcknowledgeProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const inReport = parseOpening(useSearch({ from: '__root__' }).report) !== null
  const [place, setPlace] = useState(inReport)
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<AckNotice | null>(null)
  const busy = useRef(false)
  if (place !== inReport) {
    setPlace(inReport)
    setNotice(null)
  }

  const send = useCallback(async (request: AcknowledgeRequest) => {
    if (busy.current) return
    busy.current = true
    setPending(true)
    setNotice(null)
    const readAgain = () => Promise.all(CHANGED.map((queryKey) => client.invalidateQueries({ queryKey })))
    try {
      const { status, body } = await api.alertAcknowledge(request)
      if (status === 409) {
        const { title, detail } = body as AckRefusal
        setNotice({ kind: 'refused', title, detail })
      } else {
        setNotice({ kind: 'recorded', sentence: (body as AckChanged).sentence })
      }
      // Also after a refusal: it says that the page is behind the results.
      // The wait is bounded, so that a read that never ends locks no button.
      await Promise.race([readAgain(), new Promise((resolve) => setTimeout(resolve, WRITE_TIMEOUT_MS))])
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        setNotice({ kind: 'denied', sentence: error.detail, reload: error.reload })
      } else {
        setNotice({ kind: 'failed' })
        // It may have been recorded although no answer came.
        void readAgain()
      }
    }
    busy.current = false
    // After the answers read above reached the page (the query client hands
    // them on in this queue), so no button is enabled beside its old text.
    notifyManager.schedule(() => setPending(false))
  }, [client])

  const value = useMemo(() => ({
    pending,
    notice,
    inReport,
    send: (request: AcknowledgeRequest) => void send(request),
    dismiss: () => setNotice(null),
  }), [pending, notice, inReport, send])
  return <AcknowledgeContext.Provider value={value}>{children}</AcknowledgeContext.Provider>
}
