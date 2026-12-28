import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { FLASH_MS, useFlashOnChange } from './useFlashOnChange'

function reducedMotion(on: boolean) {
  const original = window.matchMedia
  window.matchMedia = ((query: string) => ({
    ...original(query),
    matches: on && query === '(prefers-reduced-motion: reduce)',
  })) as typeof window.matchMedia
  return () => {
    window.matchMedia = original
  }
}

describe('useFlashOnChange', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('lasts 1.5 s by the clock: true at 1,499 ms, false at 1,500 ms', () => {
    const { result, rerender } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'a' } })
    rerender({ v: 'b' })
    act(() => {
      vi.advanceTimersByTime(1499)
    })
    expect(result.current).toBe(true)
    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(result.current).toBe(false)
  })

  it('leaves no timer behind when unmounted during a highlight', () => {
    const { rerender, unmount } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'a' } })
    rerender({ v: 'b' })
    expect(vi.getTimerCount()).toBe(1)
    unmount()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('is false on the first render', () => {
    const { result } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'ALL CLEAR' } })
    expect(result.current).toBe(false)
  })

  it('is true for 1.5 s after a change, then false', () => {
    const { result, rerender } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'ALL CLEAR' } })
    rerender({ v: 'ACTION REQUIRED' })
    expect(result.current).toBe(true)
    act(() => {
      vi.advanceTimersByTime(FLASH_MS - 1)
    })
    expect(result.current).toBe(true)
    act(() => {
      vi.advanceTimersByTime(1)
    })
    expect(result.current).toBe(false)
  })

  it('is not set by a render with an equal value', () => {
    const { result, rerender } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'ALL CLEAR' } })
    rerender({ v: 'ALL CLEAR' })
    expect(result.current).toBe(false)
  })

  it('restarts the 1.5 s on a second change', () => {
    const { result, rerender } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'a' } })
    rerender({ v: 'b' })
    act(() => {
      vi.advanceTimersByTime(1000)
    })
    rerender({ v: 'c' })
    act(() => {
      vi.advanceTimersByTime(1000)
    })
    expect(result.current).toBe(true)
    act(() => {
      vi.advanceTimersByTime(500)
    })
    expect(result.current).toBe(false)
  })

  it('is never true when reduced motion is requested', () => {
    const restore = reducedMotion(true)
    try {
      const { result, rerender } = renderHook(({ v }) => useFlashOnChange(v), { initialProps: { v: 'a' } })
      rerender({ v: 'b' })
      expect(result.current).toBe(false)
    } finally {
      restore()
    }
  })
})
