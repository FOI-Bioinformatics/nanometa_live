import { useEffect } from 'react'

/** The controls looked back at when the one that had the focus is gone. */
const REMEMBERED = 5

/**
 * Give the keyboard focus back when a control takes it away with itself.
 *
 * A control that waits for its request is disabled, and a dialog's buttons go
 * with the dialog when its answer arrives; a browser then leaves the focus on
 * the page body, where the keyboard user is at the top of the page again
 * (operator review of 2026-12-24). Only a focus lost that way is given back:
 * the control that lost it is looked at once the page has settled, and it
 * counts only when it is disabled or gone by then. A control that was
 * disabled takes the focus back when it is enabled again, and one that is
 * gone hands it to the most recent remembered control still in the page,
 * which is the control that opened a dialog. An operator who moved away, with
 * a key or the pointer, is left where they are, and so is one who left the
 * focus nowhere by themselves. One rule for every page, beside the dialogs'
 * own return of the focus and a component that places it itself (neither is
 * disturbed: nothing is done while something has the focus). Returns its
 * removal.
 */
export function keepFocus(doc: Document): () => void {
  let recent: HTMLElement[] = []
  //: The control whose focus was taken away; null when nothing is owed.
  let lost: HTMLElement | null = null
  const timers = new Set<ReturnType<typeof setTimeout>>()

  const nothingFocused = () => doc.activeElement === null || doc.activeElement === doc.body
  const ready = (el: HTMLElement) => el.isConnected && !el.matches(':disabled')
  const later = (run: () => void) => {
    const timer = setTimeout(() => { timers.delete(timer); run() }, 0)
    timers.add(timer)
  }

  const onFocusIn = (e: FocusEvent) => {
    const at = e.target
    if (!(at instanceof HTMLElement)) return
    lost = null
    recent = [at, ...recent.filter((el) => el !== at && el.isConnected)].slice(0, REMEMBERED)
  }
  const onFocusOut = (e: FocusEvent) => {
    const at = e.target
    if (!(at instanceof HTMLElement) || e.relatedTarget !== null) return
    // Once the page has settled: a control still in the page and enabled was
    // left by the operator, and is not owed anything.
    later(() => {
      if (!ready(at)) {
        lost = at
        restore()
      }
    })
  }
  const onPointerDown = () => { lost = null }

  const take = (el: HTMLElement | undefined) => {
    if (el !== undefined && ready(el) && nothingFocused()) el.focus({ preventScroll: true })
  }
  const restore = () => {
    if (lost === null || !nothingFocused()) return
    // Disabled and enabled again: its own. Gone: the control behind it,
    // which is the one that opened a dialog.
    const next = lost.isConnected ? (ready(lost) ? lost : undefined)
      : recent.find((el) => ready(el))
    if (next === undefined) return
    lost = null
    take(next)
    // Again after a dialog's own return of the focus, which runs in a later
    // task and sends it to the body when its opener was disabled.
    later(() => take(next))
  }

  const observer = new MutationObserver(restore)
  observer.observe(doc.body, {
    subtree: true, childList: true, attributes: true, attributeFilter: ['disabled'],
  })
  doc.addEventListener('focusin', onFocusIn)
  doc.addEventListener('focusout', onFocusOut)
  doc.addEventListener('pointerdown', onPointerDown, true)
  return () => {
    observer.disconnect()
    for (const timer of timers) clearTimeout(timer)
    timers.clear()
    doc.removeEventListener('focusin', onFocusIn)
    doc.removeEventListener('focusout', onFocusOut)
    doc.removeEventListener('pointerdown', onPointerDown, true)
  }
}

export function useKeepFocus(): void {
  useEffect(() => keepFocus(document), [])
}
