import { notifyManager, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { api, WRITE_TIMEOUT_MS, type WatchlistRefusal } from '../api/client'
import { keys } from '../api/queries'
import { useSelectedSample } from '../shell/useSelectedSample'
import { failureOf, noticeOf, type WatchlistNotice } from '../watchlist/outcome'
import { WatchContext, type WatchRequest } from './watch'
import { WatchQuestion } from './WatchQuestion'

/** The star whose request is in flight: its button, its organism and the state asked for. */
interface Pressed { star: HTMLButtonElement; organism: string | undefined; asked: boolean }

/** The server's question before the pressed star ends a present alert, and the request it is of. */
interface Question { title: string; detail: string; request: WatchRequest; star: Pressed }

function sendRequest(request: WatchRequest, sample: string | null) {
  const { watched, confirmed } = request
  return request.kind === 'entry' ? api.watchlistEntriesEnabled([request.entryId], watched, confirmed === true)
    : api.organismWatched(request.taxid, { sample, watched, confirmed })
}

/**
 * What takes the focus after the pressed star: itself, or, when the card went
 * to the other section, the star of the same organism that holds the state
 * asked for. (Two watched organisms can be counted under one taxid: the one
 * left is still on and is not taken for it.) Where the card is gone, the
 * answer's own button: never another organism's star, which a second press
 * would switch.
 */
function focusAfter({ star, organism, asked }: Pressed): HTMLElement | null {
  if (star.isConnected) return star
  return document.querySelector<HTMLElement>(organism === undefined ? '[data-watch-notices] button'
    : `button[data-star][data-organism="${organism}"][aria-pressed="${asked}"]`)
    ?? document.querySelector<HTMLElement>('[data-watch-notices] button')
}

/**
 * The star's request in flight and its last answer, for the whole page.
 * Nothing is assumed of an answer: the Organisms page is read again and
 * draws the stars as the server then holds them, and they wait until it is
 * in. One request at a time. The other pages follow by config.changed,
 * which every change of the watchlist sends.
 */
export function WatchProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const [sample] = useSelectedSample()
  const [pending, setPending] = useState(false)
  const [notice, setNotice] = useState<WatchlistNotice | null>(null)
  const [question, setQuestion] = useState<Question | null>(null)
  const [kept, setKept] = useState<HTMLButtonElement | null>(null)
  const busy = useRef(false)
  const pressed = useRef<Pressed | null>(null)

  // The pressed star is disabled while it waits, and its card can go to the
  // other section: the focus is given back, without scrolling the page and
  // only when the operator went nowhere else meanwhile.
  useEffect(() => {
    if (pressed.current === null) return
    if (pending) {
      const elsewhere = (event: Event) => {
        if (event.target !== pressed.current?.star) pressed.current = null
      }
      const types = ['focusin', 'pointerdown']
      for (const type of types) document.addEventListener(type, elsewhere, true)
      return () => {
        for (const type of types) document.removeEventListener(type, elsewhere, true)
      }
    }
    const last = pressed.current
    pressed.current = null
    if (document.activeElement === null || document.activeElement === document.body) {
      focusAfter(last)?.focus({ preventScroll: true })
    }
  }, [pending])

  // "Keep watching" gives the focus back to the star, once the dialog is gone.
  useEffect(() => {
    if (question === null) kept?.focus({ preventScroll: true })
  }, [kept, question])

  const send = useCallback(async (request: WatchRequest, star: Pressed) => {
    busy.current = true
    pressed.current = star
    setPending(true)
    setNotice(null)
    try {
      const answer = await sendRequest(request, sample ?? null)
      const refusal = answer.status === 409 ? answer.body as WatchlistRefusal : null
      if (refusal?.code === 'confirm_alert') {
        // Nothing changed: the dialog takes the focus, and gives it back.
        pressed.current = null
        setKept(null)
        setQuestion({ title: refusal.title, detail: refusal.detail, request, star })
        busy.current = false
        setPending(false)
        return
      }
      setNotice(noticeOf(answer))
    } catch (error) {
      setNotice(failureOf(error))
    }
    // Also after a refusal, which says that the page is behind, and without
    // an answer, when the change may have been made. The wait is bounded, so
    // that a read that never ends locks no star.
    await Promise.race([
      Promise.all([keys.organismsAll, keys.watchlistAll].map((queryKey) => client.invalidateQueries({ queryKey }))),
      new Promise((resolve) => setTimeout(resolve, WRITE_TIMEOUT_MS)),
    ])
    busy.current = false
    // After the answers read above reached the page (the query client hands
    // them on in this queue), so no star is enabled beside its old state.
    notifyManager.schedule(() => setPending(false))
  }, [client, sample])

  const value = useMemo(() => ({
    pending,
    notice,
    send: (request: WatchRequest, star: HTMLButtonElement) => {
      if (!busy.current) void send(request, { star, organism: star.dataset.organism, asked: request.watched })
    },
    dismiss: () => setNotice(null),
  }), [pending, notice, send])
  const keep = ({ star }: Question) => {
    setQuestion(null)
    setKept(star.star)
  }
  const switchOff = ({ request, star }: Question) => {
    setQuestion(null)
    if (!busy.current) void send({ ...request, confirmed: true }, star)
  }
  return (
    <WatchContext.Provider value={value}>
      {children}
      {question === null ? null : (
        <WatchQuestion title={question.title} text={question.detail}
          onKeep={() => keep(question)} onSwitchOff={() => switchOff(question)} />
      )}
    </WatchContext.Provider>
  )
}
