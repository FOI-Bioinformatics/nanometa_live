import { useCallback, useEffect, useRef, useState } from 'react'

/**
 * A text field that starts from a default the server sends: the default is
 * set when it arrives unless the field was changed before then (typed,
 * cleared or chosen in a browser), whatever the field holds at that moment.
 * A test that typed while the default was on its way had the default set
 * between the clearing and the typing, and its folder written after it
 * (CI of PR #104, 2026-12-15).
 */
export function useDefaultedField(fallback: string | undefined): [string, (value: string) => void] {
  const [value, setValue] = useState('')
  const changed = useRef(false)
  useEffect(() => {
    if (changed.current || fallback === undefined) return
    changed.current = true
    setValue(fallback)
  }, [fallback])
  const change = useCallback((next: string) => {
    changed.current = true
    setValue(next)
  }, [])
  return [value, change]
}
