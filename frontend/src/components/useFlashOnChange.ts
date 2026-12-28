import { useEffect, useState } from 'react'

/** How long a changed value stays highlighted. */
export const FLASH_MS = 1500

const REDUCED_MOTION = '(prefers-reduced-motion: reduce)'

const reducedMotion = () => window.matchMedia?.(REDUCED_MOTION).matches === true

/**
 * True for FLASH_MS after `value` changes (compared with Object.is), so the
 * caller can highlight it briefly. Never on the first render, and never when
 * the browser asks for reduced motion. A second change restarts the period.
 */
export function useFlashOnChange(value: unknown): boolean {
  const [seen, setSeen] = useState(value)
  // Counts the changes that flash; each one restarts the timer below.
  const [changes, setChanges] = useState(0)
  const [flashing, setFlashing] = useState(false)
  // A change is noticed while rendering (React's pattern for state that
  // follows a prop), so the highlight shows in the same commit as the value.
  if (!Object.is(seen, value)) {
    setSeen(value)
    if (!reducedMotion()) {
      setChanges((n) => n + 1)
      setFlashing(true)
    }
  }
  useEffect(() => {
    if (changes === 0) return
    const timer = setTimeout(() => setFlashing(false), FLASH_MS)
    return () => clearTimeout(timer)
  }, [changes])
  return flashing
}
