// The navigation of a narrow window (shell.css): hidden until its button in
// the top bar opens it. In a wide window the button is not drawn and the
// navigation is always shown, so `open` changes nothing there.

import { useRouterState } from '@tanstack/react-router'
import { useEffect, useId, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react'

export function useNavMenu() {
  const id = useId()
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(pathname)
  const button = useRef<HTMLButtonElement>(null)
  // Another page (also by Back, or a link outside the menu) closes it.
  if (at !== pathname) {
    setAt(pathname)
    setOpen(false)
  }
  // Opened from the top bar: the focus goes to the page's own link, so that
  // the keyboard does not have to cross the whole header to reach the menu.
  useEffect(() => {
    if (!open) return
    const menu = document.getElementById(id)
    const link = menu?.querySelector<HTMLElement>('a[aria-current="page"]') ?? menu?.querySelector<HTMLElement>('a')
    link?.focus()
  }, [open, id])
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  return {
    id,
    open,
    button,
    toggle: () => setOpen((o) => !o),
    onNavClick: (e: MouseEvent) => {
      if (open && (e.target as Element).closest('a') !== null) close()
    },
    onKeyDown: (e: KeyboardEvent) => {
      if (open && e.key === 'Escape') close()
    },
  }
}
