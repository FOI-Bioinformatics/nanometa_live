// Putting an organism on the watchlist and taking it off, from its card: the
// request, what it came back with, and the context that carries both
// (WatchProvider fills it, in the shell). Every star waits for one request
// and the answer is stated in one place, so they share one state. Kept apart
// from the provider so that the provider's file exports a component only.

import { createContext, useContext } from 'react'

import type { WatchlistNotice } from '../watchlist/outcome'

/**
 * What a star is of, and what it asks for (a state, never a flip).
 * `confirmed`: the operator answered the server's question, asked before an
 * organism with a present alert is switched off.
 */
export type WatchRequest = { confirmed?: true } & (
  /** A watched card: its watchlist entry, by its stable id. */
  | { kind: 'entry'; entryId: string; watched: boolean }
  /** A report row: the taxid its reads are counted under in the sample in view, which the provider adds. */
  | { kind: 'row'; taxid: number; watched: boolean })

export interface WatchActions {
  /** True from the press until the answer is in and the page was read again; every star waits. */
  pending: boolean
  notice: WatchlistNotice | null
  /** Send one star's request. `star` is the pressed button, which the focus returns to. */
  send(request: WatchRequest, star: HTMLButtonElement): void
  dismiss(): void
}

/**
 * Null outside the shell and in the catalogue (catalogue/fixed.tsx): a
 * watched card's star is then a mark and not a button, so that an example
 * cannot write.
 */
export const WatchContext = createContext<WatchActions | null>(null)

export function useWatch(): WatchActions | null {
  return useContext(WatchContext)
}
