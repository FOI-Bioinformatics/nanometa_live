import { RequestBox } from './ValidationNotices'
import { useWatch, type WatchRequest } from './watch'
import { OWN_WORDS, WORDS } from './words'

/**
 * A card's star: a toggle button that asks for the other state of the
 * organism on the watchlist. One element: its star is drawn by the style
 * sheet, and its name holds the organism (the stars of all cards read
 * alike). The word and the name stay as they are, and the state is the
 * pressed one and the filled star: Dash's other word, "Watching", beside
 * aria-pressed would state it twice. `organism` is the number its reads are
 * counted under, by which the focus finds it when its card moved. Every star
 * is disabled while one request is unanswered.
 */
export function WatchStar({ name, organism, request }: {
  name: string
  organism: number | null | undefined
  request: WatchRequest
}) {
  const actions = useWatch()
  if (actions === null) return null
  const watched = !request.watched
  return (
    <button
      type="button"
      className="nm-report-control-button nm-org-star"
      data-star={watched ? 'filled' : 'empty'}
      data-organism={organism ?? undefined}
      aria-pressed={watched}
      aria-label={`${WORDS.watch} ${name}`}
      disabled={actions.pending}
      onClick={(event) => actions.send(request, event.currentTarget)}
    >
      {WORDS.watch}
    </button>
  )
}

/**
 * The answer to a star, in two live regions of the banner: polite for a
 * change, assertive for a refusal, a 403 or a request without an answer.
 * Not on the card, which a change moves to the other section.
 */
export function WatchNotices() {
  const actions = useWatch()
  if (actions === null) return null
  const { notice, dismiss } = actions
  const box = notice === null ? null
    : <RequestBox notice={notice} failedText={OWN_WORDS.watchFailed} onDismiss={dismiss} />
  const changed = notice?.kind === 'changed'
  return (
    <div className="nm-run-notices" data-watch-notices="">
      <div role="status" aria-live="polite" aria-label={OWN_WORDS.watchNotices}>{changed ? box : null}</div>
      <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.watchNotices}>{changed ? null : box}</div>
    </div>
  )
}
