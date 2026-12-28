// The page's unsaved edits, kept in this browser tab's session storage so
// that they survive a move to another page and a reload, as Dash keeps its
// form draft (config-form-draft, storage_type "session"). Only Apply sends
// them; a draft whose version is no longer current is marked on the page and
// its Apply is refused by the server as stale.

import { useCallback, useState } from 'react'

import type { Draft } from './form'

export const DRAFT_KEY = 'nanometa-configuration-draft'

function isDraft(value: unknown): value is Draft {
  if (typeof value !== 'object' || value === null) return false
  const { base, values } = value as { base?: unknown; values?: unknown }
  return typeof base === 'string' && typeof values === 'object' && values !== null && !Array.isArray(values)
}

function readDraft(): Draft | null {
  try {
    const text = window.sessionStorage.getItem(DRAFT_KEY)
    if (text === null) return null
    const value: unknown = JSON.parse(text)
    return isDraft(value) ? value : null
  } catch {
    return null
  }
}

function writeDraft(draft: Draft | null): void {
  try {
    if (draft === null) window.sessionStorage.removeItem(DRAFT_KEY)
    else window.sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft))
  } catch {
    // Storage refused (a private window, a full quota): the draft lives in the page only.
  }
}

/** The draft and the function that replaces it (null: no unsaved edits). */
export function useDraft(): [Draft | null, (next: Draft | null) => void] {
  const [draft, setDraft] = useState<Draft | null>(readDraft)
  const update = useCallback((next: Draft | null) => {
    setDraft(next)
    writeDraft(next)
  }, [])
  return [draft, update]
}
